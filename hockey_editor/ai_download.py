"""Verified HTTPS downloads for optional local AI components."""
import hashlib,ssl,time,urllib.error,urllib.request
from pathlib import Path


def tls_context():
    import certifi
    # Keep Windows corporate/root certificates and supplement missing public roots.
    context=ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


def diagnostic(error):
    cause=getattr(error,'reason',error)
    if isinstance(cause,ssl.SSLCertVerificationError) or 'CERTIFICATE_VERIFY_FAILED' in str(error):
        return ('Не удалось проверить сертификат сервера загрузки. Проверка HTTPS включена. '
                'Проверьте дату и время Windows и установите обновления корневых сертификатов. '
                'Если используется корпоративный прокси или проверка HTTPS антивирусом, '
                'попросите администратора проверить его сертификат. Затем повторите установку.')
    if isinstance(error,urllib.error.HTTPError):
        if error.code in (401,403):return 'Сервер загрузки отказал в доступе. Проверьте доступ к GitHub и Hugging Face из сети сервера.'
        if error.code==404:return 'Файл компонента не найден у поставщика. Обновите программу; повторная установка Windows не нужна.'
    if isinstance(cause,(TimeoutError,ConnectionError)) or isinstance(error,urllib.error.URLError):
        return 'Загрузка прервалась. Проверьте интернет на сервере и повторите установку; скачанная часть будет использована повторно.'
    return str(error)


def download(url,path,digest,cancel,log):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if not url.startswith('https://'):raise ValueError('Компоненты ИИ загружаются только по HTTPS.')
    temp=path.with_suffix(path.suffix+'.part');context=tls_context()
    for attempt in range(3):
        if cancel.is_set():raise InterruptedError('Установка отменена. Скачанная часть сохранена.')
        offset=temp.stat().st_size if temp.exists() else 0
        request=urllib.request.Request(url,headers={'User-Agent':'AutoEditor-LocalAI','Range':f'bytes={offset}-'} if offset else {'User-Agent':'AutoEditor-LocalAI'})
        try:
            with urllib.request.urlopen(request,timeout=30,context=context) as response:
                if not response.geturl().startswith('https://'):raise ValueError('Сервер перенаправил загрузку на незащищённое соединение.')
                partial=response.status==206
                if partial and not response.headers.get('Content-Range','').startswith(f'bytes {offset}-'):
                    raise ValueError('Сервер вернул неверный диапазон загрузки.')
                if not partial:offset=0
                size=int(response.headers.get('Content-Length',0));total=offset;last=0
                with temp.open('ab' if partial else 'wb') as out:
                    while True:
                        if cancel.is_set():raise InterruptedError('Установка отменена. Скачанная часть сохранена.')
                        chunk=response.read(1024*1024)
                        if not chunk:break
                        out.write(chunk);total+=len(chunk)
                        if time.monotonic()-last>1:
                            log(f'{path.name}: {total//1048576} МБ'+(f' / {(size+offset)//1048576} МБ' if size else ''));last=time.monotonic()
                if size and total-offset!=size:raise ConnectionError('Неполная загрузка.')
            h=hashlib.sha256()
            with temp.open('rb') as source:
                while chunk:=source.read(1024*1024):
                    if cancel.is_set():raise InterruptedError('Установка отменена. Скачанная часть сохранена.')
                    h.update(chunk)
            if h.hexdigest()!=digest:
                temp.unlink(missing_ok=True)
                raise ValueError('Контрольная сумма загрузки не совпала. Повторите установку.')
            temp.replace(path);return
        except InterruptedError:raise
        except Exception as error:
            if isinstance(error,urllib.error.HTTPError) and error.code==416:
                # A complete stale .part is safely restarted, never accepted blindly.
                temp.unlink(missing_ok=True)
            retry=isinstance(error,(urllib.error.URLError,TimeoutError,ConnectionError)) and not isinstance(getattr(error,'reason',error),ssl.SSLCertVerificationError)
            if isinstance(error,urllib.error.HTTPError):retry=error.code in (408,416,429,500,502,503,504)
            if not retry or attempt==2:raise ValueError(diagnostic(error)) from error
            log('Связь прервалась. Повторяю загрузку…')
            if cancel.wait(1+attempt):raise InterruptedError('Установка отменена. Скачанная часть сохранена.')
