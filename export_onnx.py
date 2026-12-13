"""Exports the three models v5 runs to ONNX (half precision, any input size) into models/onnx/.
Needs the full v4 environment (torch, ultralytics, transformers) once; the v5 app itself doesn't.
Run: python export_onnx.py
"""
import os
import shutil

import onnx
import torch
from onnx import TensorProto, helper
from transformers import AutoModelForDepthEstimation
from ultralytics import YOLO

OUT = os.path.join("models", "onnx")
os.makedirs(OUT, exist_ok=True)


def best_class_head(path, nc):
    """Replace YOLO's raw output (4 + nc + mask coefs per anchor: 11.7M numbers for 600 classes) with
    boxes, best score, best class and mask coefs, computed on the GPU. A `class_mask` input (1 = wanted)
    filters classes. Everything comes out as float32, which numpy handles much faster than float16."""
    m = onnx.load(path)
    g = m.graph
    out0 = g.output[0].name
    seg = len(g.output) > 1
    opset = next(o.version for o in m.opset_import if o.domain in ("", "ai.onnx"))
    c = lambda name, vals: g.initializer.append(helper.make_tensor(name, TensorProto.INT64, [len(vals)], vals))
    c("s0", [0]); c("s4", [4]); c("snc", [4 + nc]); c("send", [1 << 30]); c("ax1", [1]); c("mshape", [1, nc, 1])
    g.input.append(helper.make_tensor_value_info("class_mask", TensorProto.FLOAT16, [nc]))
    # take a float32 image (OpenCV makes those fast) and halve it on the GPU, not in numpy
    img = g.input[0]
    img.name, old = "images", img.name
    for node in g.node:
        node.input[:] = ["images16" if i == old else i for i in node.input]
    img.type.tensor_type.elem_type = TensorProto.FLOAT
    g.node.insert(0, helper.make_node("Cast", ["images"], ["images16"], to=TensorProto.FLOAT16))
    n = [helper.make_node("Slice", [out0, "s0", "s4", "ax1"], ["b16"]),
         helper.make_node("Slice", [out0, "s4", "snc", "ax1"], ["cls"]),
         helper.make_node("Reshape", ["class_mask", "mshape"], ["m3"]),
         helper.make_node("Mul", ["cls", "m3"], ["clsm"]),
         helper.make_node("ReduceMax", ["clsm", "ax1"], ["sc16"], keepdims=0) if opset >= 18 else
         helper.make_node("ReduceMax", ["clsm"], ["sc16"], keepdims=0, axes=[1]),
         helper.make_node("ArgMax", ["clsm"], ["classes"], axis=1, keepdims=0),
         helper.make_node("Cast", ["b16"], ["boxes"], to=TensorProto.FLOAT),
         helper.make_node("Cast", ["sc16"], ["scores"], to=TensorProto.FLOAT)]
    outs = [helper.make_tensor_value_info("boxes", TensorProto.FLOAT, ["batch", 4, "anchors"]),
            helper.make_tensor_value_info("scores", TensorProto.FLOAT, ["batch", "anchors"]),
            helper.make_tensor_value_info("classes", TensorProto.INT64, ["batch", "anchors"])]
    if seg:
        n += [helper.make_node("Slice", [out0, "snc", "send", "ax1"], ["c16"]),
              helper.make_node("Cast", ["c16"], ["coefs"], to=TensorProto.FLOAT),
              helper.make_node("Cast", [g.output[1].name], ["proto"], to=TensorProto.FLOAT)]
        outs += [helper.make_tensor_value_info("coefs", TensorProto.FLOAT, ["batch", "coef", "anchors"]),
                 helper.make_tensor_value_info("proto", TensorProto.FLOAT, ["batch", "coef", "mh", "mw"])]
    g.node.extend(n)
    del g.output[:]
    g.output.extend(outs)
    onnx.checker.check_model(m)
    onnx.save(m, path)


for name in ("yolo11m-seg", "yolov8m-oiv7"):
    model = YOLO(f"{name}.pt")
    f = model.export(format="onnx", dynamic=True, half=True, device=0, simplify=True)
    best_class_head(f, len(model.names))
    shutil.move(f, os.path.join(OUT, f"{name}.onnx"))


class DepthOnly(torch.nn.Module):
    """Plain tensor in, depth tensor out (the HF model returns a dataclass)."""

    def __init__(self, m):
        super().__init__()
        self.m = m

    def forward(self, x):
        return self.m(pixel_values=x).predicted_depth


depth = AutoModelForDepthEstimation.from_pretrained("models/depth-anything-v2-small").cuda().half().eval()
x = torch.randn(1, 3, 392, 518, device="cuda", dtype=torch.half)
torch.onnx.export(DepthOnly(depth), x, os.path.join(OUT, "depth-anything-v2-small.onnx"), dynamo=False,
                  input_names=["image"], output_names=["depth"], opset_version=17,
                  dynamic_axes={"image": {2: "h", 3: "w"}, "depth": {1: "h", 2: "w"}})
for f in sorted(os.listdir(OUT)):
    print(f, round(os.path.getsize(os.path.join(OUT, f)) / 1e6, 1), "MB")
