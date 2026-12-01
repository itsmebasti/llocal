import threading
import time
import uuid

import pytest
from hypothesis import given, strategies as strategy

import app.queue
from app.queue import gpu_turn, queued_jobs, reorder_queue, run_job, stop_job
from app.state import active_jobs, job_queue, model_activity, queue_state, queue_turn


names = {}


def queue_names():
    return [names[job_id] for job_id in job_queue]


def wait_until(condition, seconds=5):
    deadline = time.time() + seconds
    while not condition():
        assert time.time() < deadline, 'timed out'
        time.sleep(0.01)


class Job:
    """A job on its own thread that holds its turn until released."""

    def __init__(self, name, ran, nested=False, kind='chat', comfy=False, model='writer'):
        job_id = f'{name} {uuid.uuid4()}'
        self.job_id = job_id
        names[job_id] = name
        self.release = threading.Event()
        self.reenter = threading.Event()
        self.error = None
        job = {'jobId': job_id, 'text': job_id, 'model': model, 'kind': kind, **({'comfy': True} if comfy else {})}

        def work():
            ran.append(name)
            if nested:
                self.reenter.wait(5)
                with gpu_turn(job_id):
                    ran.append(f'{name} again')
            self.release.wait(5)
            ran.append(f'{name} done')

        def run():
            try:
                run_job(job, work)
            except RuntimeError as error:
                self.error = str(error)

        self.thread = threading.Thread(target=run)
        self.thread.start()
        wait_until(lambda: job_id in job_queue or name in ran or self.error)

    def finish(self):
        self.reenter.set()
        self.release.set()
        self.thread.join(5)
        assert not self.thread.is_alive()


def test_jobs_take_the_graphics_card_one_at_a_time_in_queue_order():
    ran = []
    first, second, third = Job('A', ran), Job('B', ran), Job('C', ran)
    assert names[queue_state['running']] == 'A' and queue_names() == ['A', 'B', 'C']
    for job in (first, second, third):
        job.finish()
    assert ran == ['A', 'A done', 'B', 'B done', 'C', 'C done']


def test_a_reordered_queue_runs_in_the_new_order_and_keeps_the_running_job_first():
    ran = []
    jobs = [Job(name, ran) for name in ('A', 'B', 'C', 'D')]
    reorder_queue([jobs[3].job_id, jobs[1].job_id, jobs[2].job_id])
    assert queue_names() == ['A', 'D', 'B', 'C']
    for job in jobs:
        job.release.set()
    for job in jobs:
        job.finish()
    assert [name for name in ran if ' ' not in name] == ['A', 'D', 'B', 'C']


def test_a_stopped_waiting_job_leaves_the_queue_without_running():
    ran = []
    first, second, third = Job('A', ran), Job('B', ran), Job('C', ran)
    stop_job(second.job_id)
    wait_until(lambda: second.error)
    assert second.error == 'stopped' and queue_names() == ['A', 'C'] and second.job_id not in active_jobs
    for job in (first, second, third):
        job.finish()
    assert 'B' not in ran


def test_a_job_keeps_its_turn_after_re_entering_it():
    ran = []
    first = Job('A', ran, nested=True)
    second = Job('B', ran)
    first.reenter.set()
    wait_until(lambda: 'A again' in ran)
    time.sleep(0.1)
    started_too_early = 'B' in ran
    running = queue_state['running']
    first.finish()
    second.finish()
    assert not started_too_early and running == first.job_id


@given(strategy.permutations(['B', 'C', 'D', 'E']), strategy.lists(strategy.sampled_from(['B', 'C', 'D', 'E', 'unknown']), max_size=6, unique=True))
def test_reordering_keeps_every_job_once_and_the_running_one_first(waiting, order):
    with queue_turn:
        job_queue[:] = ['A', *waiting]
        queue_state['running'] = 'A'
    reorder_queue(order)
    result = list(job_queue)
    with queue_turn:
        job_queue.clear()
        queue_state.update({'running': None, 'riders': set()})
    known = [job_id for job_id in order if job_id != 'unknown']
    assert result[0] == 'A' and sorted(result) == ['A', 'B', 'C', 'D', 'E']
    assert result[1:len(known) + 1] == known


def test_a_group_of_jobs_moves_as_one_and_keeps_its_own_order():
    with queue_turn:
        job_queue[:] = ['A', 'B', 'S1', 'C', 'S2']
        queue_state['running'] = 'A'
    active_jobs.update({'S1': {'jobId': 'S1', 'group': 'P'}, 'S2': {'jobId': 'S2', 'group': 'P'}})
    reorder_queue(['C', 'S2', 'B'])
    result = list(job_queue)
    with queue_turn:
        job_queue.clear()
        queue_state.update({'running': None, 'riders': set()})
    active_jobs.pop('S1')
    active_jobs.pop('S2')
    assert result == ['A', 'C', 'S1', 'S2', 'B']


def test_the_job_list_names_the_running_and_the_waiting_jobs():
    ran = []
    first, second = Job('A', ran), Job('B', ran)
    active_jobs['download'] = {'jobId': 'download', 'text': 'model.gguf', 'model': 'writer', 'kind': 'download'}
    listed = [(names.get(job['jobId'], job['jobId']), job['state']) for job in queued_jobs()]
    active_jobs.pop('download')
    first.finish()
    second.finish()
    assert listed == [('A', 'running'), ('B', 'waiting'), ('download', 'running')]


def test_stopping_a_running_picture_job_interrupts_comfyui(monkeypatch):
    interrupted = []
    monkeypatch.setattr(app.queue, 'interrupters', [interrupted.append])
    ran = []
    picture, chat = Job('P', ran, kind='picture', comfy=True), Job('T', ran)
    stop_job(picture.job_id)
    stop_job(chat.job_id)
    picture.finish()
    chat.finish()
    assert interrupted == [picture.job_id]


def test_a_finished_job_is_no_longer_listed():
    job_id = str(uuid.uuid4())
    assert run_job({'jobId': job_id, 'text': '', 'model': 'writer', 'kind': 'chat'}, lambda: 'answer') == 'answer'
    assert queued_jobs() == [] and job_queue == []


def test_a_failing_job_frees_the_queue():
    def broken():
        raise ValueError('model failed')

    with pytest.raises(ValueError):
        run_job({'jobId': str(uuid.uuid4()), 'text': '', 'model': 'writer', 'kind': 'chat'}, broken)
    assert job_queue == [] and queue_state['running'] is None and active_jobs == {}


def test_an_agent_session_holds_the_card_and_jobs_for_its_own_model_ride_along():
    ran = []
    session = Job('session', ran, kind='agent', model='coder')
    same_model, other_model = Job('same', ran, model='coder'), Job('other', ran, model='writer')
    wait_until(lambda: 'same' in ran)
    assert 'other' not in ran and queued_jobs()[1]['state'] == 'running' and queued_jobs()[2]['state'] == 'waiting'
    same_model.finish()
    assert 'other' not in ran
    session.finish()
    wait_until(lambda: 'other' in ran)
    other_model.finish()
    assert ran == ['session', 'same', 'same done', 'session done', 'other', 'other done']


def test_an_agent_session_goes_next_in_line_not_last():
    ran = []
    first, second, third = Job('A', ran), Job('B', ran), Job('C', ran)
    session = Job('session', ran, kind='agent', model='coder')
    assert queue_names() == ['A', 'session', 'B', 'C']
    for job in (first, session, second, third):
        job.finish()


def test_a_rider_left_alone_becomes_the_holder_so_the_queue_goes_on():
    ran = []
    session = Job('session', ran, kind='agent', model='coder')
    rider = Job('rider', ran, model='coder')
    wait_until(lambda: 'rider' in ran)
    session.finish()
    waiting = Job('next', ran, model='writer')
    assert names[queue_state['running']] == 'rider' and 'next' not in ran
    rider.finish()
    wait_until(lambda: 'next' in ran)
    waiting.finish()


def test_a_session_idle_for_a_minute_lets_the_next_job_through(monkeypatch):
    monkeypatch.setattr(app.queue, 'IDLE_SECONDS', 0.3)
    model_activity.clear()
    ran = []
    session = Job('session', ran, kind='agent', model='coder')
    waiting = Job('other', ran, model='writer')
    assert 'other' not in ran
    wait_until(lambda: 'other' in ran, seconds=8)
    waiting.finish()
    session.finish()


def test_a_session_that_just_used_its_model_keeps_the_card(monkeypatch):
    monkeypatch.setattr(app.queue, 'IDLE_SECONDS', 0.3)
    ran = []
    session = Job('session', ran, kind='agent', model='coder')
    model_activity['coder'] = time.time() + 100
    waiting = Job('other', ran, model='writer')
    time.sleep(0.6)
    assert 'other' not in ran
    session.finish()
    wait_until(lambda: 'other' in ran)
    waiting.finish()
    model_activity.clear()
