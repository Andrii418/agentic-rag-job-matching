import argparse
import tempfile
import warnings
from pathlib import Path

import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from torch import nn
from torch.nn import functional as F
from transformers import AutoModel

from requisight.paths import MODEL
from requisight.training.teacher import TEACHER


class Asking(nn.Module):
    def __init__(self, folder: Path) -> None:
        super().__init__()
        self.model = AutoModel.from_pretrained(folder, attn_implementation="eager", dtype=torch.float32).eval()

    def forward(self, tokens: torch.Tensor) -> torch.Tensor:
        return F.normalize(self.model(input_ids=tokens).last_hidden_state[:, 0], dim=-1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=Path, default=MODEL)
    target = parser.parse_args().target
    asking = Asking(TEACHER)
    with tempfile.TemporaryDirectory() as folder, warnings.catch_warnings(), torch.no_grad():
        warnings.simplefilter("ignore")
        whole = Path(folder) / "question.onnx"
        torch.onnx.export(
            asking,
            (torch.randint(5, 5000, (1, 12)),),
            str(whole),
            input_names=["tokens"],
            output_names=["vector"],
            dynamic_axes={"tokens": {1: "length"}},
            opset_version=17,
            dynamo=False,
        )
        quantize_dynamic(
            whole, target / "question.onnx", weight_type=QuantType.QInt8, per_channel=True, reduce_range=True
        )
    print(f"{(target / 'question.onnx').stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
