"""Generate a weight-free offline file-picker fixture. No model downloads."""
from hashlib import sha256
from pathlib import Path
from onnx import TensorProto, checker, helper as h

# Broadcast a single mean over the contract shape. Never use as a detector.
f = TensorProto.FLOAT
graph = h.make_graph(
    [h.make_node("ReduceMean", ["images"], ["mean"], keepdims=0),
     h.make_node("Expand", ["mean", "shape"], ["output0"])],
    "edge_synthetic_file_check",
    [h.make_tensor_value_info("images", f, [1, 3, 640, 640])],
    [h.make_tensor_value_info("output0", f, [1, 84, 8400])],
    [h.make_tensor("shape", TensorProto.INT64, [3], [1, 84, 8400])],
)
model = h.make_model(graph, opset_imports=[h.make_opsetid("", 13)], ir_version=8)
checker.check_model(model)
data = model.SerializeToString()
directory = Path(__file__).resolve().parents[1] / "app/src/test/resources"
directory.mkdir(parents=True, exist_ok=True)
(directory / "synthetic-check.bin").write_bytes(data)
manifest = f"""schema=traxis-edge-1
model=synthetic-check
version=1.0.0
license=LicenseRef-LocalFixture
usage=offline-verification
input=images:float32:1x3x640x640
output=output0:float32:1x84x8400
bytes={len(data)}
sha256={sha256(data).hexdigest()}
""".encode("ascii")
(directory / "synthetic-check.manifest").write_bytes(manifest)
print(sha256(manifest).hexdigest())
