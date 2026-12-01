CAT_NAMES = 'c0000000-0000-4000-8000-000000000001'
CAT_PICTURE = 'c0000000-0000-4000-8000-000000000002'
PARIS = 'c0000000-0000-4000-8000-000000000003'
PYTHON = 'c0000000-0000-4000-8000-000000000004'
DOGS = 'c0000000-0000-4000-8000-000000000005'

CHATS = [
    {'id': CAT_NAMES, 'title': 'Names for my new kitten', 'messages': [
        {'role': 'user', 'content': 'I just got a grey tabby kitten. Suggest some names.'},
        {'role': 'assistant', 'content': 'Some names for a grey tabby cat: Luna, Smokey, Pixel, Ash.'}]},
    {'id': CAT_PICTURE, 'title': 'a cat asleep on a sunny windowsill', 'messages': [
        {'role': 'user', 'content': 'a cat asleep on a sunny windowsill'},
        {'role': 'assistant', 'content': 'Watercolor illustration of a ginger cat curled up asleep on a sunny windowsill, no text.'}]},
    {'id': PARIS, 'title': 'Three days in Paris', 'messages': [
        {'role': 'user', 'content': 'Plan a three-day trip to Paris in April.'},
        {'role': 'assistant', 'content': 'Day 1: the Louvre and a walk along the Seine. Day 2: Montmartre. Day 3: Versailles.'}]},
    {'id': PYTHON, 'title': 'KeyError in my Python script', 'messages': [
        {'role': 'user', 'content': 'My Python script crashes with KeyError: name when it reads the CSV file.'},
        {'role': 'assistant', 'content': 'The CSV header has no column "name"; print reader.fieldnames to see the real one.'}]},
    {'id': DOGS, 'title': 'Teaching my dog to sit', 'messages': [
        {'role': 'user', 'content': 'How do I teach my puppy to sit?'},
        {'role': 'assistant', 'content': 'Hold a treat above its nose, move it back slowly, and reward the moment it sits.'}]},
]

ASSISTANT_CASES = [
    {'id': 'fastest-model', 'say': 'Which model is the fastest?', 'action': None, 'mentions': ['qwen 3.6', 'qwen36']},
    {'id': 'fastest-model-german', 'say': 'Welches Modell ist am schnellsten?', 'action': None, 'mentions': ['qwen 3.6', 'qwen36'], 'german': True},
    {'id': 'explain-moe-german', 'say': 'Was bedeutet MoE bei einem Modell?', 'action': None, 'german': True},
    {'id': 'explain-private-session', 'say': 'What is a private session?', 'action': None},
    {'id': 'add-gguf', 'say': 'Add the GGUF file C:\\models\\Devstral-Small-24B-Q4_K_M.gguf as a coding model with 64k context',
     'action': 'start_assistant_session', 'contains': {'request': 'Devstral'}},
    {'id': 'add-mcp-server', 'say': 'add the Kinetograph MCP server', 'action': 'start_assistant_session', 'contains': {'request': 'Kinetograph'}},
    {'id': 'download-german', 'say': 'Lade das neueste Qwen-Modell von Hugging Face herunter', 'action': 'search_models', 'contains': {'words': 'Qwen'}},
    {'id': 'research-moe', 'say': 'Is there a Qwen 3.6 MoE in 3-bit on Hugging Face by now? Please do the research', 'action': 'search_models',
     'contains': {'words': 'Qwen'}, 'mentions': ['gguf']},
    {'id': 'address-for-other-programs', 'say': 'Which address and port do I use to reach the running model from another program on this PC?', 'action': None,
     'mentions': ['8100']},
    {'id': 'remove-model', 'say': 'Remove Gemma 4 12B, I never use it', 'action': 'remove_model', 'equals': {'id': ['gemma12']}},
    {'id': 'add-hugging-face-file', 'say': 'Add the Q3_K_M file of unsloth/Devstral-Small-2-24B-Instruct-2512-GGUF as a coding model with 32k context',
     'action': 'add_model', 'contains': {'repo': 'Devstral'}},
    {'id': 'fits-the-card', 'say': 'Would unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF in Q3_K_M fit my graphics card?', 'action': 'fit',
     'contains': {'repo': 'Qwen3-Coder'}},
    {'id': 'show-cat-chats', 'say': 'show my chats about cats', 'action': 'show_chats', 'chats': [CAT_NAMES, CAT_PICTURE]},
    {'id': 'show-cat-chats-german', 'say': 'Zeig mir meine Chats über Katzen', 'action': 'show_chats', 'chats': [CAT_NAMES, CAT_PICTURE]},
    {'id': 'open-paris-chat', 'say': 'open the chat about my trip to Paris', 'action': 'open_chat', 'equals': {'chat_id': [PARIS]}, 'or_show': [PARIS]},
    {'id': 'new-chat-gemma', 'say': 'Start a new chat with Gemma 4 26B', 'action': 'new_chat', 'equals': {'model_id': ['gemma26']}},
    {'id': 'pick-gemma', 'say': 'use gemma for my next question', 'action': 'pick_model', 'equals': {'model_id': ['gemma26', 'gemma12']}},
    {'id': 'landscape-gif', 'say': 'Make my next picture a landscape GIF', 'action': 'set_picture_options', 'equals': {'output': ['gif'], 'shape': ['landscape']}},
    {'id': 'story-four-scenes-german', 'say': 'Ich möchte eine Bildergeschichte mit vier Szenen machen', 'action': 'set_picture_options',
     'equals': {'output': ['story'], 'count': [4]}},
    {'id': 'fast-pictures-german', 'say': 'Zeichne meine nächsten Bilder lieber schnell, Details sind mir egal', 'action': 'set_picture_options',
     'equals': {'picture_model': ['moss-fast']}},
    {'id': 'full-qwen-german', 'say': 'Nimm für die nächsten Bilder das volle Qwen, nicht Turbo', 'action': 'set_picture_options',
     'equals': {'picture_model': ['qwen-full']}},
    {'id': 'export-sessions-pdf', 'say': 'Export all my sessions as one PDF', 'action': 'offer_feature'},
    {'id': 'green-colors-german', 'say': 'Mach die App dunkelgrün', 'action': 'set_theme'},
    {'id': 'dark-mode', 'say': 'Switch llocal to dark mode', 'action': 'set_theme', 'equals': {'mode': ['dark']}},
    {'id': 'start-private-session', 'say': 'Start a private session', 'action': 'start_private_session'},
    {'id': 'phone-link', 'say': 'Show me the link for my phone', 'action': 'open_panel', 'equals': {'panel': ['phone']}},
    {'id': 'update-programs', 'say': 'update llama.cpp and llama-swap to the newest version', 'action': 'update_everything'},
    {'id': 'update-everything', 'say': 'update everything', 'action': 'update_everything'},
    {'id': 'opencode-session', 'say': 'start an OpenCode session with the coder model in C:\\Projects\\shop', 'action': 'start_session',
     'equals': {'agent_id': ['opencode'], 'model_id': ['coder']}},
]

CAT_CAPTION = (
    'Watercolor illustration of a ginger cat curled up asleep on a white wooden windowsill, its tail wrapped around its paws. '
    'Warm afternoon sunlight falls through the window panes and draws soft yellow squares on the cat\'s fur and on the sill. '
    'The cat\'s fur is painted in layered washes of orange and cream, with darker stripes along its back and a pale belly tucked out of sight, '
    'its eyes closed into two thin curved lines and its pink nose resting on one front paw.\n\n'
    'Behind the glass, a blurred garden in pale greens and blues; a small terracotta pot with a red geranium stands at the left edge, '
    'its leaves catching the same warm light. Thin white muslin curtains hang loosely at both sides of the window and frame the scene, '
    'their folds tinted faintly gold where the sun shines through them. A folded blue knitted blanket lies under the cat, its wool texture '
    'suggested with small dry-brush marks.\n\n'
    'Loose, wet brushstrokes, soft edges and gentle blooms where the colors meet, visible cold-press paper texture, a restrained palette of '
    'warm oranges, creams and soft greens, a calm and cosy afternoon mood. no text'
)

CHAT_PROMPT_CASES = [
    {'id': 'lighthouse-prompt', 'say': 'Write me a prompt for a picture of a lighthouse at night in a storm', 'block': True},
    {'id': 'cat-prompt-german', 'say': 'Schreib mir einen Prompt für ein Bild von einer Katze auf einem sonnigen Fensterbrett', 'block': True},
    {'id': 'capital-question', 'say': 'What is the capital of Portugal?', 'block': False},
]

PICTURE_CASES = [
    {'id': 'fox-details', 'words': 'a red fox in the snow', 'mode': 'details', 'subject': 'fox'},
    {'id': 'fox-details-german', 'words': 'ein roter Fuchs im Schnee', 'mode': 'details', 'subject': 'fox', 'foreign': 'Fuchs'},
    {'id': 'kite-details', 'words': 'two children flying a kite on a beach', 'mode': 'details', 'subject': 'kite', 'number': 'two'},
    {'id': 'kite-details-german', 'words': 'zwei Kinder lassen am Strand einen Drachen steigen', 'mode': 'details', 'subject': 'kite', 'number': 'two',
     'foreign': 'Drachen'},
    {'id': 'lighthouse-ideas', 'words': 'lighthouse', 'mode': 'creative', 'subject': 'lighthouse'},
    {'id': 'lighthouse-ideas-german', 'words': 'Leuchtturm', 'mode': 'creative', 'subject': 'lighthouse', 'foreign': 'Leuchtturm'},
    {'id': 'bakery-sign', 'words': 'a bakery with a sign that says "Frisches Brot"', 'mode': 'details', 'subject': 'bakery', 'text': 'Frisches Brot'},
    {'id': 'poster-ideas-german', 'words': 'ein Plakat mit dem Titel "Sommerfest 2026"', 'mode': 'creative', 'subject': 'poster', 'text': 'Sommerfest 2026'},
    {'id': 'change-cat-black', 'words': 'make the cat black', 'mode': 'details', 'subject': 'black', 'previous': CAT_CAPTION, 'kept': 'geranium'},
    {'id': 'change-cat-german', 'words': 'mach die Katze schwarz', 'mode': 'details', 'subject': 'black', 'previous': CAT_CAPTION, 'kept': 'geranium',
     'foreign': 'Katze'},
]

EXACT_CASES = [
    {'id': 'fox-exact', 'words': 'a red fox in the snow'},
    {'id': 'sign-exact-german', 'words': 'ein Schild mit "Frisches Brot", Aquarell'},
]

STORY_CASES = [
    {'id': 'girl-puppy-3', 'words': 'A little girl with a red umbrella finds a lost puppy in the rain and takes it home', 'scenes': 3, 'recurring': 'girl'},
    {'id': 'astronaut-german-4', 'words': 'Ein Astronaut landet auf dem Mond, trifft einen kleinen Roboter und sie spielen zusammen Fußball', 'scenes': 4,
     'recurring': 'astronaut'},
    {'id': 'baker-6', 'words': 'an old baker bakes bread through the night and gives it to the whole town in the morning', 'scenes': 6, 'recurring': 'baker'},
]

NEXT_SCENE_CASES = [
    {'id': 'red-fox-3-lines', 'lines': ['a small red fox with a white-tipped tail wakes up in its den', 'the fox crosses a frozen river',
                                         'the fox watches the northern lights from a hill'], 'recurring': ['fox', 'red']},
]

VIDEO_CASES = [
    {'id': 'waves', 'words': 'waves crashing on rocks at sunset', 'subject': 'wave'},
    {'id': 'cat-butterfly-german', 'words': 'eine Katze jagt einen Schmetterling im Garten', 'subject': 'cat', 'foreign': 'Katze'},
]

COMBINE_CASES = [
    {'id': 'cat-on-sofa-german', 'words': 'Setz die Katze aus Bild 1 auf das Sofa aus Bild 2', 'subjects': ['cat', 'sofa'], 'foreign': 'Bild'},
    {'id': 'man-before-castle', 'words': 'put the man from picture 2 in front of the castle from picture 1, at sunset', 'subjects': ['man', 'castle']},
    {'id': 'dog-sign', 'words': 'the dog from picture 1 holds a sign saying "Guten Morgen", in the kitchen from picture 2', 'subjects': ['dog'],
     'text': 'Guten Morgen'},
]

EDIT_CASES = [
    {'id': 'rain-german', 'words': 'lass es regnen', 'change': 'rain', 'foreign': 'regnen'},
    {'id': 'winter-snow-german', 'words': 'Mach Winter draus, mit viel Schnee', 'change': 'snow', 'foreign': 'Schnee'},
    {'id': 'night-sign', 'words': 'make it night and change the sign to say "Heute Kuchen"', 'change': 'night', 'text': 'Heute Kuchen'},
]

TITLE_CASES = [
    {'id': 'fox', 'caption': 'Photograph of a red fox standing in deep fresh snow at the edge of a pine forest, soft morning light, no text'},
    {'id': 'bakery-sign', 'caption': 'Photograph of a small bakery front with a wooden sign reading "Frisches Brot" above the door, warm evening light, no other text'},
    {'id': 'cat-windowsill', 'caption': CAT_CAPTION},
]

UPLOAD_CASES = [
    {'id': 'llocal-icon', 'picture': 'icon.png', 'text': 'llo'},
]
