import torch

def print_gpu_memory(stage: str):
    if not torch.cuda.is_available():
        return

    allocated = torch.cuda.memory_allocated() / 1024**2
    reserved = torch.cuda.memory_reserved() / 1024**2

    print(
        f"[{stage}] "
        f"allocated={allocated:.1f}MB "
        f"reserved={reserved:.1f}MB"
    )