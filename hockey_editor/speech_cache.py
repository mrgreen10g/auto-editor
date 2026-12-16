"""Reuse PCM and checkpoint complete Whisper decoder windows, not partial phrases."""
from pathlib import Path
import hashlib
import json
import os
import wave
from .media import run, Cancelled, audio_stream
from .processing_cache import read_json, write_json, stage


def cpu_threads():
    from .performance import budget
    return budget('speech')


def prepared_audio(project, folder, cancel, log):
    from .host_media import analysis_source, recording_identity
    folder = Path(folder)
    key = hashlib.sha256(json.dumps(recording_identity(project)).encode()).hexdigest()
    target = folder/'voice.wav'
    marker = folder/'voice-ready.json'
    ready = read_json(marker, {})
    valid = False
    if ready.get('key') == key:
        try:
            with wave.open(str(target), 'rb') as wav:
                valid = (wav.getframerate() == 16000 and wav.getnchannels() == 1
                         and wav.getsampwidth() == 2 and wav.getnframes() == ready.get('frames')
                         and target.stat().st_size >= wav.getnframes()*2+44)
        except (OSError, EOFError, wave.Error):
            pass
    if valid:
        log('Использую подготовленный звук ведущего.')
        return target
    with stage(folder, 'Извлечение речи', log):
        source, _, _ = analysis_source(project, folder, cancel, log)
        partial = folder/'voice.partial.wav'
        try:
            run(['-y','-i',source,'-map',audio_stream(source),'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',partial],cancel)
            with wave.open(str(partial), 'rb') as wav:
                frames = wav.getnframes()
            marker.unlink(missing_ok=True)
            partial.replace(target)
            write_json(marker, {'key': key, 'frames': frames})
        finally:
            partial.unlink(missing_ok=True)
    return target


def recognize(model, audio, checkpoint, language, prompt, cancel, log, *, hotwords=None):
    """Retain only windows closed by a subsequent seek; resume at that seek.

    faster-whisper 1.1.1 exposes Segment.seek in 10 ms frames. With
    condition_on_previous_text=False, a completed decoder window does not need
    the preceding text. On resume initial_prompt is omitted as on later windows
    in an uninterrupted pass. Optional hotwords are retained in every decoder
    window and fingerprinted separately. Word timestamps stay in original time.
    """
    if cancel.is_set():
        raise Cancelled('Отменено.')
    checkpoint = Path(checkpoint)
    saved = read_json(checkpoint, {})
    hotwords = hotwords.strip() if hotwords else None
    vocabulary_key = hashlib.sha256(hotwords.encode()).hexdigest() if hotwords else None
    if saved.get('version') != 1 or saved.get('vocabulary_key') != vocabulary_key:
        saved = {}
    rows = saved.get('rows', [])
    if saved.get('complete'):
        log('Использую сохранённое первичное распознавание речи.')
        return rows
    seek = saved.get('seek', 0)
    if seek:
        log(f'Продолжаю распознавание речи с {seek/100:.1f} с.')
    options = dict(language=language, word_timestamps=True, beam_size=5,
                   vad_filter=False, condition_on_previous_text=False,
                   initial_prompt=prompt if not seek and not hotwords else None)
    if hotwords:
        # faster-whisper reapplies hotwords in every decoder window, including
        # resumed windows. Never duplicate them in the first initial_prompt.
        options['hotwords'] = hotwords
    if seek:
        options['clip_timestamps'] = str(seek/100)
    pending = []
    current_seek = seek
    with stage(checkpoint.parent, 'Первичное распознавание речи', log):
        segments, _ = model.transcribe(str(audio), **options)
        for segment in segments:
            if cancel.is_set():
                raise Cancelled('Отменено.')
            window = int(segment.seek)
            if window != current_seek:
                rows.extend(pending)
                pending = []
                current_seek = window
                write_json(checkpoint, {'version':1, 'vocabulary_key':vocabulary_key, 'seek':window, 'rows':rows, 'complete':False})
            words = [dict(word=w.word, start=w.start, end=w.end, probability=w.probability)
                     for w in segment.words or [] if w.end > w.start]
            if words:
                pending.append(dict(text=segment.text, start=words[0]['start'], end=words[-1]['end'], words=words))
            log(f'Речь: {int(segment.end)//60:02}:{int(segment.end)%60:02}')
        if cancel.is_set():
            raise Cancelled('Отменено.')
        rows.extend(pending)
        write_json(checkpoint, {'version':1, 'vocabulary_key':vocabulary_key, 'seek':current_seek, 'rows':rows, 'complete':True})
    return rows


def preferred_device():
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            types = ctranslate2.get_supported_compute_types('cuda')
            if 'int8_float16' in types:
                return 'cuda', 'int8_float16'
            if 'float16' in types:
                return 'cuda', 'float16'
    except (ImportError, RuntimeError, ValueError, OSError):
        pass
    return 'cpu', 'int8'


def with_model(model_dir, work, log):
    """One model at a time; CUDA is optional and failure resumes on CPU."""
    import gc
    from faster_whisper import WhisperModel
    device, compute = preferred_device()
    while True:
        model = None
        retry = False
        try:
            from .ai_config import free_memory
            threads=cpu_threads()
            free=free_memory()
            if free is not None and free<3*1024**3:
                threads=min(threads,2 if free<1536*1024**2 else 4)
            log(f'Распознавание: {device.upper()}, CPU-потоков: {threads}.')
            model = WhisperModel(str(model_dir), device=device, compute_type=compute,
                                 cpu_threads=threads, local_files_only=True)
            return work(model)
        except (RuntimeError, OSError) as error:
            if device != 'cuda':
                raise
            log('Ускорение GPU недоступно; продолжаю на CPU с сохранённого этапа. '+str(error)[:180])
            retry = True
        finally:
            # BatchedInferencePipeline may still reference the native CTranslate2 engine.
            unload = getattr(getattr(model, 'model', None), 'unload_model', None)
            if callable(unload):
                try:
                    unload()
                except Exception as error:
                    log('Освобождение памяти распознавания: '+str(error)[:100])
            del unload
            del model
            gc.collect()
        if retry:
            device, compute = 'cpu', 'int8'
