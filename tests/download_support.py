"""Run transfer workers with a finite deadline and clean up their aria2 children."""
import subprocess
import psutil


def run_worker(command, *, capture_output=True, text=True, timeout=35):
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=text)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException:
        try:
            children = psutil.Process(process.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            children = []
        for child in reversed(children):
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
        process.kill()
        process.communicate()
        psutil.wait_procs(children, timeout=5)
        raise
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
