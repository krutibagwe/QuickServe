import psutil
import GPUtil
import time

def monitor_resources():
    while True:
        # CPU and RAM
        cpu_percent = psutil.cpu_percent()
        memory = psutil.virtual_memory()
        
        # GPU
        gpus = GPUtil.getGPUs()
        if gpus:
            gpu = gpus[0]
            print(f"CPU: {cpu_percent}% | RAM: {memory.percent}% | "
                  f"GPU: {gpu.load*100:.1f}% | VRAM: {gpu.memoryUtil*100:.1f}%")
        
        time.sleep(5)

if __name__ == "__main__":
    monitor_resources()