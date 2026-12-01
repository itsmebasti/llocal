import os
import re
import subprocess
import tempfile
from pathlib import Path

LOCAL = Path(os.environ['LOCALAPPDATA'])
WHISPER = LOCAL / 'whisper.cpp' / 'bin' / 'Release' / 'whisper-cli.exe'
WHISPER_MODEL = LOCAL / 'whisper.cpp' / 'models' / 'ggml-small-q5_1.bin'
PIPER = LOCAL / 'piper' / 'piper' / 'piper.exe'
VOICES = {'de': LOCAL / 'piper' / 'voices' / 'de_DE-thorsten-medium.onnx', 'en': LOCAL / 'piper' / 'voices' / 'en_US-lessac-medium.onnx'}
THREADS = '16'
GERMAN_WORDS = {'und', 'der', 'die', 'das', 'ist', 'nicht', 'ich', 'du', 'sie', 'mit', 'ein', 'eine', 'auf', 'für', 'es', 'den', 'dem', 'zu', 'wie', 'auch', 'oder'}
ENGLISH_WORDS = {'and', 'the', 'is', 'not', 'you', 'with', 'a', 'an', 'on', 'for', 'it', 'to', 'of', 'how', 'also', 'or', 'this', 'that', 'are', 'in'}


def voice_status():
    return {'hear': WHISPER.exists() and WHISPER_MODEL.exists(), 'speak': PIPER.exists() and all(voice.exists() for voice in VOICES.values())}


def hear(wav):
    """What was said in a WAV recording, in its own language, by whisper.cpp on the processor."""
    with tempfile.TemporaryDirectory() as folder:
        recording = Path(folder) / 'recording.wav'
        recording.write_bytes(wav)
        said = run([str(WHISPER), '-m', str(WHISPER_MODEL), '-f', str(recording), '-t', THREADS, '-l', 'auto', '-nt', '-np'])
    return ' '.join(said.split())


def speak(text):
    """The text read aloud as WAV by Piper, with the German or the English voice, whichever the text is in."""
    with tempfile.TemporaryDirectory() as folder:
        sound = Path(folder) / 'speech.wav'
        run([str(PIPER), '--model', str(VOICES[language(text)]), '--output_file', str(sound)], speakable(text).encode('utf-8'))
        return sound.read_bytes()


def speakable(text):
    """What a listener needs of an answer: no code blocks, tables, links' addresses or Markdown marks."""
    text = re.sub(r'```.*?(```|$)', ' ', text, flags=re.DOTALL)
    text = re.sub(r'^\|.*\|\s*$', ' ', text, flags=re.MULTILINE)
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    text = re.sub(r'https?://\S+', ' ', text)
    text = re.sub(r'[*_`#>]+', '', text)
    return ' '.join(text.split())


def language(text):
    words = re.findall(r'[a-zäöüß]+', text.lower())
    return 'de' if sum(word in GERMAN_WORDS for word in words) > sum(word in ENGLISH_WORDS for word in words) else 'en'


def run(command, data=None):
    finished = subprocess.run(command, input=data, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    if finished.returncode:
        raise RuntimeError(finished.stderr.decode('utf-8', 'replace').strip().splitlines()[-1])
    return finished.stdout.decode('utf-8', 'replace')
