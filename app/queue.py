from contextlib import contextmanager
import time

from .chats import session
from .notify import notify_done
from .state import active_jobs, cancelled, current, interrupters, job_previews, job_queue, model_activity, queue_state, queue_turn

IDLE_SECONDS = 60


def run_job(job, work):
    active_jobs[job['jobId']] = job
    started = time.time()
    job['started'] = started
    job['private'] = getattr(current, 'device', None) if session['private'] else None
    done = False
    try:
        with gpu_turn(job['jobId']):
            result = work()
        done = True
        return result
    finally:
        active_jobs.pop(job['jobId'])
        job_previews.pop(job['jobId'], None)
        if done:
            notify_done(job, time.time() - started, remote=getattr(current, 'remote', False))


@contextmanager
def gpu_turn(job_id):
    """One job holds the graphics card at a time; an agent session holds it until it ends, and jobs for the session's own model ride along."""
    if queue_state['running'] == job_id or job_id in queue_state['riders']:
        if is_cancelled(job_id):
            raise RuntimeError('stopped')
        yield
        return
    with queue_turn:
        job_queue.insert(1 if is_agent(job_id) and queue_state['running'] else len(job_queue), job_id)
        while not (is_cancelled(job_id) or job_queue[0] == job_id or rides_along(job_id) or holder_is_idle(job_id)):
            queue_turn.wait(5)
        if is_cancelled(job_id):
            job_queue.remove(job_id)
            queue_turn.notify_all()
            raise RuntimeError('stopped')
        if job_queue[0] == job_id:
            queue_state['running'] = job_id
        else:
            queue_state['riders'].add(job_id)
    try:
        yield
    finally:
        with queue_turn:
            job_queue.remove(job_id)
            queue_state['riders'].discard(job_id)
            if queue_state['running'] == job_id:
                queue_state['running'] = None
            if queue_state['running'] is None and job_queue and job_queue[0] in queue_state['riders']:
                queue_state['running'] = job_queue[0]
                queue_state['riders'].discard(job_queue[0])
            queue_turn.notify_all()


def is_agent(job_id):
    return active_jobs.get(job_id, {}).get('kind') == 'agent'


def rides_along(job_id):
    running = queue_state['running']
    return bool(running) and is_agent(running) and not is_agent(job_id) and active_jobs.get(job_id, {}).get('model') == active_jobs[running]['model']


def holder_is_idle(job_id, now=None):
    """An agent session that has not used its model for a minute lets the next job through; the session's next request waits for llama-swap to swap back."""
    running = queue_state['running']
    if not running or not is_agent(running) or queue_state['riders'] or job_queue[1:2] != [job_id]:
        return False
    holder = active_jobs.get(running, {})
    last_used = max(model_activity.get(holder.get('model'), 0), holder.get('started', 0))
    return (now or time.time()) - last_used > IDLE_SECONDS


def reorder_queue(order):
    """The waiting jobs take the page's order; the jobs of one group (a session and the subtasks it handed out) move together, where the
    first of them was put, and keep their order among themselves."""
    with queue_turn:
        held = [job_id for job_id in job_queue if job_id == queue_state['running'] or job_id in queue_state['riders']]
        waiting = [job_id for job_id in job_queue if job_id not in held]
        requested = [job_id for job_id in order if job_id in waiting] + [job_id for job_id in waiting if job_id not in order]
        groups = list(dict.fromkeys(group_of(job_id) for job_id in requested))
        job_queue[:] = held + [job_id for group in groups for job_id in waiting if group_of(job_id) == group]
        queue_turn.notify_all()


def group_of(job_id):
    return active_jobs.get(job_id, {}).get('group') or job_id


def queued_jobs():
    tracked_now = dict(active_jobs)
    with queue_turn:
        order = [job_id for job_id in job_queue if job_id in tracked_now]
        held = {queue_state['running'], *queue_state['riders']}
    preparing = [job_id for job_id in tracked_now if job_id not in order]
    return [{**{key: value for key, value in tracked_now[job_id].items() if key != 'end'},
             'state': 'running' if job_id in held or tracked_now[job_id]['kind'] == 'download' else 'waiting'}
            for job_id in order + preparing]


def stop_job(job_id):
    cancelled.add(job_id)
    with queue_turn:
        queue_turn.notify_all()
        job = active_jobs.get(job_id, {})
        running = queue_state['running'] == job_id or job_id in queue_state['riders']
    if running and job.get('comfy'):
        for interrupt in interrupters:
            interrupt(job_id)
    if running and job.get('end'):
        job['end']()


def is_cancelled(job_id):
    return job_id in cancelled
