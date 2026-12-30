"""Convert local FP32 OMZ 2023.0 files to a candidate ONNX (never installs it)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib, sys
import openvino as ov, openvino2onnx as o, onnx, onnxruntime as ort

xml = Path(sys.argv[1])
output = Path(sys.argv[2])
for file, digest in [
    (
        xml,
        "5467807d2432f717edc7d1d121399c3bc62f483a8b7a444be844a2415a1a036979cff8fc652b6ab1e692d62ff6723c6e",
    ),
    (
        xml.with_suffix(".bin"),
        "4bc69a94aeab8c9141c1531e13bdd93224ba1048602d8f80c697f4e376700569677cd72e4a75c7e9dc2dbccef61582e2",
    ),
]:
    if hashlib.sha384(file.read_bytes()).hexdigest() != digest:
        raise ValueError("Incorrect OMZ file")
m = ov.Core().read_model(str(xml))
d = m.get_results()[0].input_value(0).get_node()
vals = d.input_values()
for v, name in zip(vals, ["offsets", "probs", "priors"]):
    v.get_node().friendly_name = name
    v.get_tensor().set_names({name})

with TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "heads.xml")
    ov.serialize(ov.Model(vals, m.get_parameters()), path)
    p = o.convert(path, print_passes=False)
onnx.checker.check_model(p)
data = p.SerializeToString()
s = ort.InferenceSession(data)
print([(t.name, t.shape) for t in s.get_inputs() + s.get_outputs()], p.opset_import)
print(hashlib.sha256(data).hexdigest())
with output.open("xb") as f:
    f.write(data)
