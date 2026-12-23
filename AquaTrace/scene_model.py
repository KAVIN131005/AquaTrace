"""Offline inference for the bundled TideTrace EfficientNet-B0 / U-Net++ weights."""
from pathlib import Path
import numpy as np
import torch
from torch.nn import functional as F

ROOT = Path(__file__).resolve().parent
RASTER = ROOT / 'processed/sentinel1_20240115_sigma0_db.tif'
WEIGHTS = ROOT / 'oil_unet_bucket/oil_unet_best.pt'

class Segmenter:
    def __init__(self):
        torch.set_num_threads(4)
        data = torch.load(WEIGHTS, map_location='cpu', weights_only=True)
        self.w = data['state_dict']
        self.norm = data['meta']['normalisation']

    def conv(self, x, key, stride=1, groups=1):
        w = self.w[key+'.weight']
        return F.conv2d(x, w, self.w.get(key+'.bias'), stride, w.size(-1)//2, groups=groups)

    def bn(self, x, key):
        return F.batch_norm(x, *(self.w[key+'.'+s] for s in
                               ('running_mean','running_var','weight','bias')))

    def encode(self,x):
        x = F.silu(self.bn(self.conv(x,'encoder.conv_stem',2),'encoder.bn1'))
        features = [x]
        for i, count in enumerate([1,2,2,3,3,4,1]):
            for j in range(count):
                p = f'encoder.blocks.{i}.{j}.'
                skip = x
                if i:
                    x = F.silu(self.bn(self.conv(x,p+'conv_pw'),p+'bn1'))
                stride = 2 if not j and i in (1,2,3,5) else 1
                x = self.conv(x,p+'conv_dw',stride,x.size(1))
                x = F.silu(self.bn(x,p+('bn2' if i else 'bn1')))
                gate = F.silu(self.conv(x.mean((2,3),keepdim=True),p+'se.conv_reduce'))
                x = x * self.conv(gate,p+'se.conv_expand').sigmoid()
                x = self.bn(self.conv(x,p+('conv_pwl' if i else 'conv_pw')),p+('bn3' if i else 'bn2'))
                if j:
                    x = x + skip
            if i in (1,2,4,6):
                features.append(x)
        return features[::-1]

    @torch.inference_mode()
    def __call__(self, bands):
        # Match the bundled training loader's ascending median order (VH, VV, VH).
        a = (bands[[0,1,0]] - self.norm['mean_db']) / self.norm['std_db']
        enc = self.encode(torch.from_numpy(a).unsqueeze(0).contiguous(memory_format=torch.channels_last))
        nodes = {}
        for end in range(5):
            for start in range(end if end < 4 else 0,-1,-1):
                x = enc[start] if start == end else nodes[start,end-1]
                x = F.interpolate(x,scale_factor=2,mode='nearest')
                if end < 4:
                    x = torch.cat([x]+[nodes[k,end] for k in range(start+1,end+1)]+[enc[end+1]],1)
                for n in [1,2]:
                    p = f'decoder.blocks.x_{start}_{end}.conv{n}.'
                    x = F.relu(self.bn(self.conv(x,p+'0'),p+'1'))
                nodes[start,end] = x
        return self.conv(x,'segmentation_head.0').softmax(1)[0,2].numpy()
