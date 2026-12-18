"""Build rectangular variants of the bundled static YOLO11n graph without retraining.
Build only: pip install onnx==1.17.0. Run from the project root.
"""
import argparse
from pathlib import Path
import numpy as np
import onnx
from onnx import numpy_helper

def build(width,height,target):
    model=onnx.load('yolo11n.onnx')
    dims=model.graph.input[0].type.tensor_type.shape.dim
    assert [d.dim_value for d in dims]==[1,3,640,640]
    assert width%32==height%32==0
    dims[2].dim_value=height
    dims[3].dim_value=width
    grids=[];steps=[]
    for stride in (8,16,32):
        y,x=np.mgrid[:height//stride,:width//stride]
        grids.append(np.stack((x,y)).reshape(1,2,-1).astype('float32')+.5)
        steps.append(np.full((1,x.size),stride,dtype='float32'))
    anchors=np.concatenate(grids,axis=2)
    strides=np.concatenate(steps,axis=1)
    count=strides.size
    model.graph.output[0].type.tensor_type.shape.dim[-1].dim_value=count
    changes=0
    for node in model.graph.node:
        if node.op_type!='Constant':continue
        tensor=node.attribute[0].t
        a=numpy_helper.to_array(tensor)
        if a.shape==(1,2,8400):new=anchors
        elif a.shape==(1,8400):new=strides
        elif a.ndim==1 and a.size and a[-1]==8400:new=np.array([*a[:-1],count],dtype=a.dtype)
        elif np.array_equal(a,[1,2,128,400]):new=np.array([1,2,128,width*height//1024],dtype=a.dtype)
        elif np.array_equal(a,[1,128,20,20]):new=np.array([1,128,height//32,width//32],dtype=a.dtype)
        else:continue
        tensor.CopyFrom(numpy_helper.from_array(new))
        changes+=1
    assert changes==8
    for entry in model.metadata_props:
        if entry.key=='imgsz':entry.value=str([height,width])
    onnx.checker.check_model(model,full_check=True)
    onnx.save(model,str(target))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('width',type=int)
    parser.add_argument('height',type=int)
    parser.add_argument('target',type=Path)
    args=parser.parse_args()
    build(args.width,args.height,args.target)
