"""Create a weight-free brightness diagnostic with the candidate raw COCO layout."""
from hashlib import sha256
from pathlib import Path
from onnx import TensorProto, checker, helper as h

# No learned parameters. The brightness of the input controls one synthetic score.
f = TensorProto.FLOAT
graph = h.make_graph(
    [
        h.make_node("ReduceMean", ["rgb"], ["level"], axes=[1, 2, 3], keepdims=0),
        h.make_node("Concat", ["prefix", "level", "tail"], ["flat"], axis=0),
        h.make_node("Reshape", ["flat", "shape"], ["probe"]),
    ],
    "brightness_diagnostic",
    [h.make_tensor_value_info("rgb", f, [1, 3, 32, 32])],
    [h.make_tensor_value_info("probe", f, [1, 84, 1])],
    [
        h.make_tensor("prefix", f, [6], [16, 16, 16, 16, 0, 0]),
        h.make_tensor("tail", f, [77], [0] * 77),
        h.make_tensor("shape", TensorProto.INT64, [3], [1, 84, 1]),
    ],
)
model = h.make_model(graph, opset_imports=[h.make_opsetid("", 13)], ir_version=8)
checker.check_model(model)
data = model.SerializeToString()
target = Path(__file__).resolve().parents[1] / "app/src/main/assets/brightness-probe.bin"
target.parent.mkdir(parents=True, exist_ok=True)
target.write_bytes(data)
print(len(data), sha256(data).hexdigest())
