from pathlib import Path
import subprocess,sys,shutil,importlib.metadata,json,os
root=Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0,str(root))
from hockey_editor import __version__
from hockey_editor.desktop_art import logo
icon=root/'build'/'AutoEditor.ico';icon.parent.mkdir(exist_ok=True)
logo(256).save(icon,format='ICO',sizes=[(n,n) for n in (16,24,32,48,64,128,256)])
from hockey_editor.mobile_downloads import deno_path
cmd=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--windowed','--onedir','--name','AutoEditor','--icon',str(icon),
     '--collect-all','yt_dlp','--collect-all','yt_dlp_ejs','--collect-all','deno',
     '--collect-all','espeakng_loader','--collect-all','imageio_ffmpeg','--collect-all','num2words',
     '--collect-all','rapidocr_onnxruntime','--collect-all','onnxruntime','--collect-data','cv2',
     '--collect-all','faster_whisper','--collect-all','ctranslate2','--collect-all','av','--collect-all','tokenizers','--collect-data','certifi',
     '--add-data','hockey_editor/face_data'+os.pathsep+'hockey_editor/face_data',
     '--add-data','hockey_editor/mini_web'+os.pathsep+'hockey_editor/mini_web',
     '--add-binary',deno_path()+os.pathsep+'deno_bin',
     '--collect-submodules','scipy.signal','--hidden-import','scipy.special._special_ufuncs','main.py']
subprocess.run(cmd,check=True)
dest=root/'dist'/'AutoEditor';licenses=dest/'licenses';licenses.mkdir(exist_ok=True)
for name in ['numpy','scipy','pillow','espeakng-loader','imageio-ffmpeg','num2words','pyinstaller','docopt','rapidocr-onnxruntime','onnxruntime','opencv-python','shapely','pyclipper','PyYAML','protobuf','faster-whisper','ctranslate2','av','tokenizers','huggingface-hub','requests','google-auth-oauthlib','google-auth','requests-oauthlib','oauthlib','pyasn1','pyasn1-modules','yt-dlp','yt-dlp-ejs','deno','brotli','websockets','mutagen','pycryptodomex']:
    dist=importlib.metadata.distribution(name)
    for f in dist.files or []:
        if any(term in str(f).lower() for term in ('license','copying','notice')):
            source=Path(dist.locate_file(f))
            if source.is_file():
                target=licenses/name/str(f);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
shutil.copy2(root/'docs'/'QUICKSTART_RU.md',dest/'START_HERE_RU.txt')
shutil.copy2(root/'THIRD_PARTY.md',dest/'THIRD_PARTY.txt')
shutil.copy2(root/'docs'/'GOOGLE_DRIVE_RU.md',dest/'GOOGLE_DRIVE_RU.txt')
shutil.copy2(root/'docs'/'MOBILE_ROADMAP_RU.md',dest/'MOBILE_ROADMAP_RU.txt')
shutil.copy2(root/'docs'/'MOBILE_CREATE_RU.md',dest/'MOBILE_CREATE_RU.txt')
shutil.copy2(root/'docs'/'VERSION_0_8_6_RU.md',dest/'VERSION_0_8_6_RU.txt')
shutil.copy2(root/'docs'/'LIVE_EDITOR_PLAN_RU.md',dest/'LIVE_EDITOR_PLAN_RU.txt')
shutil.copy2(root/'docs'/'VERSION_0_8_7_RU.md',dest/'VERSION_0_8_7_RU.txt')
shutil.copy2(root/'docs'/'VERSION_0_8_9_RU.md',dest/'VERSION_0_8_9_RU.txt')
shutil.copy2(root/'docs'/'VERSION_0_8_9_RC2_RU.md',dest/'VERSION_0_8_9_RC2_RU.txt')
# Verify a frozen EXE, not merely its Python source.
report=root/'build'/'bundle-check.json'
subprocess.run([str(dest/'AutoEditor.exe'),'--self-test',str(report)],check=True,timeout=120)
result=json.loads(report.read_text(encoding='utf-8'))
if result.get('status')!='ok':raise RuntimeError(result)
subprocess.run([str(dest/'AutoEditor.exe'),'--smoke-gui'],check=True,timeout=45)
shutil.copy2(report,dest/'bundle-check.json')
shutil.make_archive(str(root/'dist'/f'AutoEditor-{__version__}-Windows'),'zip',root/'dist','AutoEditor')
print('Windows bundle built and checked.')
