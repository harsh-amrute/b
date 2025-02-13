import psutil
import os

def stop_process_using_directory(target_dir):
    for proc in psutil.process_iter(attrs=['pid', 'cwd', 'name']):
        try:
            process_cwd = proc.info['cwd']
            if process_cwd and os.path.abspath(process_cwd) == os.path.abspath(target_dir):
                print(f"Stopping process {proc.info['name']} (PID: {proc.info['pid']}) using {process_cwd}")
                proc.terminate()  # Graceful termination
                proc.wait(timeout=5)  # Wait for process to exit
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass  # Ignore processes that terminate while iterating

if __name__ == "__main__":
    target_directory = os.getcwd()  # Change this to the specific directory if needed
    stop_process_using_directory(target_directory)
