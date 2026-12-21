"""Export the torchvision MobileNet appearance baseline for the laptop worker."""

import argparse
from pathlib import Path

import onnx
import torch
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

from appearance_worker import MODEL


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    network = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.IMAGENET1K_V1).eval()
    features = torch.nn.Sequential(network.features, network.avgpool, torch.nn.Flatten()).eval()
    torch.set_num_threads(1)
    torch.onnx.export(features, torch.zeros(1, 3, 224, 224), str(args.output),
                      dynamo=False, opset_version=17, input_names=["vehicle"], output_names=["appearance"])
    graph = onnx.load(args.output)
    onnx.helper.set_model_props(graph, {"traxis_model_version": MODEL})
    onnx.checker.check_model(graph)
    onnx.save(graph, args.output)
    print(f"Exported {MODEL}.")


if __name__ == "__main__":
    main()
