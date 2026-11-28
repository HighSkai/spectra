"""Verify the training environment: CUDA visible, gsplat kernels compile, a tiny render works."""

import sys
import time

import torch

print(f"torch {torch.__version__}, CUDA runtime {torch.version.cuda}")
if not torch.cuda.is_available():
    sys.exit("CUDA is not available to PyTorch - check the NVIDIA driver and the torch CUDA build")
props = torch.cuda.get_device_properties(0)
print(f"GPU: {props.name}, {props.total_memory / 2**30:.1f} GB, compute capability {props.major}.{props.minor}")

import gsplat  # noqa: E402

t0 = time.time()
dev = "cuda"
n = 2000
means = torch.randn(n, 3, device=dev)
means[:, 2] += 6.0
quats = torch.nn.functional.normalize(torch.randn(n, 4, device=dev), dim=-1)
scales = torch.rand(n, 3, device=dev) * 0.05
opacities = torch.rand(n, device=dev)
colors = torch.rand(n, 3, device=dev)
viewmats = torch.eye(4, device=dev)[None]
K = torch.tensor([[300.0, 0, 160], [0, 300.0, 120], [0, 0, 1]], device=dev)[None]
img, alpha, _ = gsplat.rasterization(means, quats, scales, opacities, colors, viewmats, K, 320, 240,
                                     packed=True)
torch.cuda.synchronize()
print(f"gsplat {gsplat.__version__}: rendered {tuple(img.shape)} in {time.time() - t0:.1f} s "
      f"(includes one-time kernel compilation), mean alpha {alpha.mean().item():.3f}")
print("OK")
