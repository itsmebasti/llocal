"""ComfyUI nodes that pass pictures and videos in and out of a job as base64 text, so ComfyUI never writes them to its folders."""
import base64
import io

import av
import numpy as np
import torch
from PIL import Image


class LlocalImageFromBase64:
    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {'data': ('STRING', {'multiline': False})}}

    RETURN_TYPES = ('IMAGE',)
    FUNCTION = 'decode'
    CATEGORY = 'llocal'

    def decode(self, data):
        image = Image.open(io.BytesIO(base64.b64decode(data))).convert('RGB')
        return (torch.from_numpy(np.array(image).astype(np.float32) / 255.0)[None],)


class LlocalImageToBase64:
    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {'images': ('IMAGE',)}}

    RETURN_TYPES = ()
    FUNCTION = 'encode'
    OUTPUT_NODE = True
    CATEGORY = 'llocal'

    def encode(self, images):
        return {'ui': {'png_base64': [png_base64(image) for image in images]}}


class LlocalVideoToBase64:
    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {'images': ('IMAGE',), 'fps': ('INT', {'default': 24}), 'format': (['mp4', 'gif'],)}}

    RETURN_TYPES = ()
    FUNCTION = 'encode'
    OUTPUT_NODE = True
    CATEGORY = 'llocal'

    def encode(self, images, fps, format):
        frames = [to_pil(image) for image in images]
        data = mp4_bytes(frames, fps) if format == 'mp4' else gif_bytes(frames, fps)
        return {'ui': {'video_base64': [base64.b64encode(data).decode()]}}


def png_base64(image):
    buffer = io.BytesIO()
    to_pil(image).save(buffer, 'PNG', compress_level=4)
    return base64.b64encode(buffer.getvalue()).decode()


def to_pil(image):
    return Image.fromarray(np.clip(255.0 * image.cpu().numpy(), 0, 255).astype(np.uint8))


def mp4_bytes(frames, fps):
    buffer = io.BytesIO()
    with av.open(buffer, mode='w', format='mp4') as container:
        stream = container.add_stream('libx264', rate=fps, options={'crf': '19'})
        stream.width, stream.height = frames[0].size
        stream.pix_fmt = 'yuv420p'
        for frame in frames:
            container.mux(stream.encode(av.VideoFrame.from_image(frame)))
        container.mux(stream.encode())
    return buffer.getvalue()


def gif_bytes(frames, fps):
    scale = min(1.0, 640 / frames[0].width)
    size = (round(frames[0].width * scale), round(frames[0].height * scale))
    small = [frame.resize(size, Image.LANCZOS) for frame in frames]
    buffer = io.BytesIO()
    small[0].save(buffer, 'GIF', save_all=True, append_images=small[1:], duration=round(1000 / fps), loop=0)
    return buffer.getvalue()


NODE_CLASS_MAPPINGS = {'LlocalImageFromBase64': LlocalImageFromBase64, 'LlocalImageToBase64': LlocalImageToBase64,
                       'LlocalVideoToBase64': LlocalVideoToBase64}
