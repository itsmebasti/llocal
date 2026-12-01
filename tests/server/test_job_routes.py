import uuid

from app.state import active_jobs, job_previews


def test_the_job_list_shows_every_queued_job_with_its_model_and_kind(llocal, swap, gpu_holder, waiting_for):
    waiting = llocal.chat_in_background('a question', model='coder')
    waiting_for(2)
    listed = llocal.get('/api/jobs').json()
    gpu_holder.release()
    waiting.events()
    assert [(job['text'], job['model'], job['kind'], job['state']) for job in listed] == [
        ('holding the card', 'moss', 'picture', 'running'), ('a question', 'coder', 'chat', 'waiting')]


def test_the_job_list_is_the_same_for_every_device(llocal, swap, gpu_holder, waiting_for):
    waiting = llocal.chat_in_background('a question')
    waiting_for(2)
    seen = [llocal.get('/api/jobs', device=device).json() for device in ('pc', 'phone')]
    gpu_holder.release()
    waiting.events()
    assert seen[0] == seen[1] and len(seen[0]) == 2


def test_a_reorder_names_unknown_jobs_harmlessly(llocal, gpu_holder):
    assert [job['jobId'] for job in llocal.post('/api/queue', {'order': [str(uuid.uuid4())]}).json()] == [gpu_holder.job_id]


def test_a_download_shows_as_running_next_to_the_queue(llocal):
    active_jobs['download'] = {'jobId': 'download', 'text': 'model.gguf', 'model': 'writer', 'kind': 'download', 'stage': '1.0 of 4.0 GB'}
    listed = llocal.get('/api/jobs').json()
    active_jobs.pop('download')
    assert listed == [{'jobId': 'download', 'text': 'model.gguf', 'model': 'writer', 'kind': 'download', 'stage': '1.0 of 4.0 GB', 'state': 'running', 'private': False}]


def test_preview_frames_of_a_running_job_are_served(llocal):
    job_id = str(uuid.uuid4())
    job_previews[job_id] = [b'\x89PNG first', b'\x89PNG second']
    response = llocal.get(f'/api/jobs/{job_id}/preview/1')
    job_previews.pop(job_id)
    assert response.status == 200 and response.body == b'\x89PNG second' and response.headers['content-type'] == 'image/png'
