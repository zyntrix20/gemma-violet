"""Phone-friendly re-encoding of the port's audio and video (ffmpeg)."""
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

MOBILE = os.environ.get('BH_MOBILE', '1') != '0'
# Videos keep their original quality unless BH_VIDEO_REENCODE=1.
REENCODE_VIDEO = os.environ.get('BH_VIDEO_REENCODE', '0') == '1'
VIDEO_HEIGHT = int(os.environ.get('BH_VIDEO_HEIGHT', '480'))


def _run(cmd, src, dst):
    tmp = dst + '.tmp' + os.path.splitext(dst)[1]
    try:
        r = subprocess.run(cmd + [tmp], capture_output=True, timeout=1800)
        if r.returncode == 0 and os.path.getsize(tmp) > 0:
            os.replace(tmp, dst)
            return True
    except Exception:
        pass
    if os.path.exists(tmp):
        os.remove(tmp)
    shutil.copyfile(src, dst)
    return False


def audio_job(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    # Audio is never re-encoded: quality stays exactly as in the original mod.
    shutil.copyfile(src, dst)
    return True


def video_job(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if not (MOBILE and REENCODE_VIDEO):
        shutil.copyfile(src, dst)
        return True
    cmd = ['ffmpeg', '-v', 'error', '-y', '-i', src,
           '-vf', "scale=-2:'min(%d,ih)',fps=30" % VIDEO_HEIGHT,
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '28', '-profile:v', 'main', '-pix_fmt', 'yuv420p',
           '-c:a', 'copy', '-movflags', '+faststart', '-f', 'mp4']
    return _run(cmd, src, dst)


def run_all(jobs, workers=None):
    """jobs: [(fn, src, dst)]; returns the number that fell back to a plain copy."""
    workers = workers or max(2, (os.cpu_count() or 2))
    with ThreadPoolExecutor(workers) as ex:
        results = list(ex.map(lambda j: j[0](j[1], j[2]), jobs))
    return sum(1 for r in results if not r)
