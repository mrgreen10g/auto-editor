# Third-party components

## Russian fallback speech in 0.7.5

- Systran/faster-whisper-small: https://huggingface.co/Systran/faster-whisper-small ; pinned revision 536b0662742c02347bc0e980a01041f333bce120. The model metadata declares MIT. The converted multilingual Whisper small model is used locally via the existing faster-whisper/CTranslate2 dependencies.
- The four model files are SHA-256 checked and downloaded separately on demand (~460 MiB). No user recordings are sent to a speech service. Existing Uzbek weights are unchanged.

## Uzbek speech in 0.7

- faster-whisper and CTranslate2: MIT; PyAV, Tokenizers and Hugging Face Hub licenses are copied from installed distributions.
- Uzbek model: https://huggingface.co/hostmepanda/whisper-large-v3-turbo-uzbek-ct2 ; pinned revision c1122214fcea840e8fab399df10d22ad7c56919f. The model card declares MIT. It converts the Uzbek fine-tune qirol4006/Whisper-3-turbo-uzbek.
- Tokenizer: https://huggingface.co/openai/whisper-large-v3-turbo ; revision 41f01f3fe87f28c78e2fbf8b568835947dd65ed9, MIT.
- Model weights are downloaded separately, pinned and SHA-256 checked. User audio/video is not sent to a speech service.

The application bundle includes third-party software with its own license terms. Its build script copies installed distribution license files into `licenses/`.

- Python / tkinter — https://www.python.org/ — PSF and Tcl/Tk licenses.
- NumPy — https://github.com/numpy/numpy — BSD-3-Clause.
- SciPy — https://github.com/scipy/scipy — BSD-3-Clause, with bundled library notices.
- Pillow — https://github.com/python-pillow/Pillow — HPND.
- eSpeak NG — https://github.com/espeak-ng/espeak-ng — GPL-3.0-or-later; Russian voice data are included. Source and build instructions are available upstream.
- espeakng-loader — https://github.com/thewh1teagle/espeakng-loader — loader MIT; bundled eSpeak NG retains its own license.
- FFmpeg / imageio-ffmpeg — https://github.com/imageio/imageio-ffmpeg — wrapper BSD-2-Clause; bundled FFmpeg and codecs retain their upstream licenses. See the bundled FFmpeg license and `ffmpeg -version` build configuration.
- num2words — https://github.com/savoirfairelinux/num2words — LGPL-2.1.
- PyInstaller — https://github.com/pyinstaller/pyinstaller — GPL-2.0-or-later with its bootloader exception.

No user recordings, scripts, media files or local project files are included in the source repository or generic application bundle.

## Optional local review translation

MADLAD-400-3B-MT (Apache-2.0): https://huggingface.co/google/madlad400-3b-mt .
The optional int8 CTranslate2 conversion is downloaded separately from
https://huggingface.co/lifeai-dev/madlad400-3b-mt-ct2-int8 at a pinned revision,
with SHA-256 verification. Model weights are not included in the application bundle.
Translation runs locally and never changes rendered overlay text.
Machine translation quality varies; it is not a verifier for betting claims.

## Added in 0.2

- RapidOCR ONNX Runtime 1.4.4 (Apache-2.0), including distributed PaddleOCR detection/recognition model files and their upstream notices.
- ONNX Runtime 1.22.1 (MIT): local CPU inference; telemetry disabled before inference-session creation.
- OpenCV Python 4.11 (Apache-2.0; packaged third-party notices also apply).
- Shapely (BSD-3-Clause) and its GEOS components (LGPL-2.1); pyclipper (MIT / Clipper notices); PyYAML (MIT), protobuf (BSD-3-Clause).

Dependency license files are copied into the Windows bundle's licenses directory. Models are included in the package; user media is not sent to a recognition service.

## Added in 0.3

OpenCV's packaged Haar cascade data is included for local presenter orientation checks. The original notices embedded in the cascade XML files remain intact. Team logos are supplied by the user; the application fits and resizes them without generating brand details.

## Auto Editor 0.12.0a23

YuNet face detection (MIT), from https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet.
The original face_detection_yunet_2023mar.onnx model and LICENSE are in hockey_editor/face_data.
The model detects face positions locally for shot framing. It does not identify presenters.
