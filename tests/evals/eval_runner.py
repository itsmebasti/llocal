import json
import urllib.request

from app.config import swap_headers

SWAP = 'http://127.0.0.1:8100'
LLOCAL = 'http://127.0.0.1:7878'


def get_json(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read())


def chat(body):
    request = urllib.request.Request(f'{SWAP}/v1/chat/completions', json.dumps({**body, 'chat_template_kwargs': {'enable_thinking': False}}).encode(),
                                     swap_headers())
    # Note: the first request of a run waits for llama-swap to load the model.
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read())['choices'][0]['message']


def comfy_text_writer(model_id, calls):
    # Note: stands in for app.comfy.run_comfy_job, answering each TextGenerate node through llama-swap, so the real workflow builders and parsers run.
    def run_comfy_job(workflow, job_id, while_waiting=None):
        outputs = {}
        for node_id, node in workflow.items():
            if node['class_type'] != 'TextGenerate':
                continue
            inputs = node['inputs']
            preview_id = next(other_id for other_id, other in workflow.items() if other['class_type'] == 'PreviewAny' and other['inputs']['source'][0] == node_id)
            messages = [{'role': 'system', 'content': inputs['system_prompt']}, {'role': 'user', 'content': user_content(workflow, inputs)}]
            text = chat({'model': model_id, 'messages': messages, 'max_tokens': inputs['max_length'], **sampling(inputs)})['content']
            calls.append({'node': node_id, 'prompt': inputs['prompt'], 'output': text})
            outputs[preview_id] = {'text': [text]}
        return outputs, 0
    return run_comfy_job


def user_content(workflow, inputs):
    if 'image' not in inputs:
        return inputs['prompt']
    picture = workflow[inputs['image'][0]]['inputs']['data']
    return [{'type': 'text', 'text': inputs['prompt']}, {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{picture}'}}]


def sampling(inputs):
    # Note: a fixed seed instead of the workflow's random one, so two runs of a prompt version are comparable.
    return {'temperature': inputs['sampling_mode.temperature'], 'top_k': inputs['sampling_mode.top_k'], 'top_p': inputs['sampling_mode.top_p'],
            'min_p': inputs['sampling_mode.min_p'], 'repeat_penalty': inputs['sampling_mode.repetition_penalty'], 'seed': 1} if inputs['sampling_mode'] == 'on' else {'temperature': 0}
