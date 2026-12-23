import csv
import json
import random
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms

from oil_spill_sar_dataset.train_full_unet import CombinedLoss, UNet


ROOT = Path(__file__).resolve().parent
DATA_ROOT = ROOT / "oilspill-detection-dataset-main"
OUT = ROOT / "artifacts" / "sentinel1_public_unet"
HEIGHT, WIDTH = 192, 256


class SpillPairs(Dataset):
    def __init__(self, split, augment=False):
        with (DATA_ROOT / "splits" / f"{split}.csv").open(newline="", encoding="utf-8") as handle:
            self.rows = list(csv.DictReader(handle))
        self.augment = augment
        self.image_transform = transforms.Compose([
            transforms.Resize((HEIGHT, WIDTH)),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ])
        self.mask_transform = transforms.Resize((HEIGHT, WIDTH), interpolation=transforms.InterpolationMode.NEAREST)

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        image = Image.open(DATA_ROOT / row["image_path"]).convert("RGB")
        mask = Image.open(DATA_ROOT / row["mask_path"]).convert("L")
        if self.augment:
            if random.random() < 0.5:
                image, mask = transforms.functional.hflip(image), transforms.functional.hflip(mask)
            if random.random() < 0.5:
                image, mask = transforms.functional.vflip(image), transforms.functional.vflip(mask)
        x = self.image_transform(image)
        y = (np.asarray(self.mask_transform(mask), dtype=np.uint8) > 0).astype(np.float32)
        return x, torch.from_numpy(y).unsqueeze(0)


def score(model, loader, device, threshold=0.5):
    tp = fp = fn = tn = 0
    model.eval()
    with torch.inference_mode():
        for images, masks in loader:
            predictions = torch.sigmoid(model(images.to(device))) >= threshold
            labels = masks.to(device).bool()
            tp += int((predictions & labels).sum())
            fp += int((predictions & ~labels).sum())
            fn += int((~predictions & labels).sum())
            tn += int((~predictions & ~labels).sum())
    union = tp + fp + fn
    return {
        "pixel_iou": tp / union if union else 1.0,
        "pixel_dice": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 1.0,
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "confusion_pixels": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
    }


def main():
    random.seed(42)
    np.random.seed(42)
    torch.manual_seed(42)
    torch.set_num_threads(min(4, torch.get_num_threads()))
    device = torch.device("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    if not (DATA_ROOT / "splits" / "train.csv").is_file():
        raise FileNotFoundError(f"Dataset splits not found under {DATA_ROOT}")
    OUT.mkdir(parents=True, exist_ok=True)
    train_loader = DataLoader(SpillPairs("train", augment=True), batch_size=4, shuffle=True, num_workers=0)
    val_loader = DataLoader(SpillPairs("val"), batch_size=4, shuffle=False, num_workers=0)
    test_loader = DataLoader(SpillPairs("test"), batch_size=4, shuffle=False, num_workers=0)
    model = UNet().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.0003, weight_decay=0.0001)
    criterion = CombinedLoss()
    best_iou = -1.0
    stale = 0
    history = []
    for epoch in range(1, 16):
        model.train()
        train_loss = 0.0
        for images, masks in train_loader:
            images, masks = images.to(device), masks.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = criterion(model(images), masks)
            loss.backward()
            optimizer.step()
            train_loss += float(loss.item())
        validation = score(model, val_loader, device)
        row = {"epoch": epoch, "train_loss": train_loss / len(train_loader), "validation": validation}
        history.append(row)
        print(json.dumps(row), flush=True)
        if validation["pixel_iou"] > best_iou:
            best_iou = validation["pixel_iou"]
            stale = 0
            torch.save(model.cpu().state_dict(), OUT / "best_unet.pth")
            model.to(device)
        else:
            stale += 1
            if stale >= 4:
                break
    model.load_state_dict(torch.load(OUT / "best_unet.pth", map_location=device, weights_only=True))
    threshold_scores = {str(threshold): score(model, val_loader, device, threshold)
                        for threshold in [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]}
    selected_threshold = float(max(threshold_scores, key=lambda item: threshold_scores[item]["pixel_iou"]))
    test_metrics = score(model, test_loader, device, selected_threshold)
    report = {
        "dataset": "Oil Spill Segmentation Dataset (Sentinel-1, Cantarell, 2020)",
        "split_counts": {name: len(SpillPairs(name)) for name in ("train", "val", "test")},
        "input_size": [HEIGHT, WIDTH],
        "selected_by": "validation pixel IoU",
        "selected_threshold": selected_threshold,
        "best_validation_pixel_iou": best_iou,
        "validation_threshold_sweep": threshold_scores,
        "held_out_test": test_metrics,
        "history": history,
        "device": str(device),
        "warning": "Research benchmark only; external SAFE scene and operational performance are not validated.",
    }
    (OUT / "evaluation.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"held_out_test": test_metrics, "output": str(OUT)}, indent=2), flush=True)


if __name__ == "__main__":
    main()
