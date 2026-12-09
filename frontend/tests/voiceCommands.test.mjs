// Voice command rules (src/utils/voiceCommands.js): commands map to exactly one action; normal chat is left alone.
import test from 'node:test';
import assert from 'node:assert/strict';
import { parseCommand, parseCommands, parseConfirm, normalise, WAKE } from '../src/utils/voiceCommands.js';

const one = (t) => parseCommand(t);

test('wake word and politeness are removed', () => {
  assert.equal(normalise('Hey CARA, could you please open the settings, thanks!'), 'open the settings');
  assert.ok(WAKE.test('Cara pause the music'));
  assert.ok(!WAKE.test('I parked the car'));
});

test('navigation to every screen', () => {
  const cases = {
    'open settings': '/settings', 'go to the vehicle twin': '/vehicle-twin', 'take me to the driver twin': '/driver-twin',
    'show the environment': '/env-twin', 'open decision engine': '/decision-engine', 'show my history': '/recommendations',
    'open the conversation page': '/assistant', 'journey insights': '/insights', 'open my profile': '/profile',
    'go home': null, 'open youtube': '/apps/youtube', 'open music': '/apps/music', 'open apps': '/apps',
    'go to the overview': '/overview', 'open the start page': '/', settings: '/settings',
  };
  for (const [text, path] of Object.entries(cases)) {
    const c = one(text);
    if (path === null) continue;
    assert.equal(c?.type, 'navigate', text);
    assert.equal(c.path, path, text);
  }
  const eng = one('show me the engine');
  assert.deepEqual([eng.path, eng.part], ['/vehicle-twin', 'engine']);
  assert.equal(one('go back').type, 'back');
});

test('play, search and media controls', () => {
  assert.deepEqual(one('play Shape of You'), { type: 'media', action: 'play', query: 'shape of you', kind: 'music', app: 'music' });
  assert.deepEqual(one('Cara, play shape of you on YouTube'), { type: 'media', action: 'play', query: 'shape of you', kind: 'video', app: 'youtube' });
  assert.equal(one('play the video of kerala travel').kind, 'video');
  assert.equal(one('play songs by Arijit Singh').query, 'arijit singh songs');
  assert.equal(one('play some music').query, null);
  assert.equal(one('play funny cat videos').kind, 'video');
  assert.deepEqual(one('search youtube for cricket highlights'), { type: 'media', action: 'search', query: 'cricket highlights', kind: 'video' });
  assert.equal(one('find lofi music').action, 'search');
  assert.equal(one('play the second one').index, 1);
  assert.equal(one('third video').index, 2);
  for (const [t, a] of [['pause', 'pause'], ['pause the music', 'pause'], ['stop the video', 'stop'], ['resume', 'resume'],
    ['next song', 'next'], ['skip this', 'next'], ['previous song', 'prev'], ['play it again', 'restart'],
    ['volume up', 'volume'], ['turn it down a bit', 'volume'], ['mute', 'mute'], ['make the video bigger', 'size'],
    ["what's playing", 'nowPlaying'], ['play', 'resume']]) {
    assert.equal(one(t)?.action, a, t);
  }
  assert.equal(one('set volume to 40').value, 40);
  assert.equal(one('turn it down').delta, -15);
});

test('settings by voice', () => {
  assert.deepEqual(one('increase the pitch'), { type: 'setting', key: 'voice_pitch', delta: 0.1 });
  assert.equal(one('lower your voice pitch a bit').delta, -0.1);
  assert.equal(one('make your voice deeper').delta, -0.1);
  assert.equal(one('set pitch to 1.3').value, 1.3);
  assert.equal(one('speak slower').key, 'voice_rate');
  assert.equal(one('talk faster').delta, 0.1);
  assert.equal(one('change your voice').type, 'voice');
  assert.equal(one('turn on auto save').value, true);
  assert.equal(one('notify me about emergencies only').value, 1);
  const two = parseCommands('open settings and increase the pitch');
  assert.deepEqual(two.map((c) => c.type), ['navigate', 'setting']);
});

test('drive and account commands', () => {
  assert.equal(one('new scenario').type, 'scenario');
  assert.equal(one('check everything again').type, 'scenario');
  assert.equal(one('log me out').type, 'signout');
  assert.equal(one('end the drive').type, 'endDrive');
  assert.deepEqual(one('call me Asha'), { type: 'profile', field: 'display_name', value: 'asha' });
  assert.equal(one('clear my history').type, 'clearHistory');
  assert.equal(one('what can I say').type, 'help');
  assert.equal(parseConfirm('yes, clear it'), true);
  assert.equal(parseConfirm('no'), false);
  assert.equal(parseConfirm('play music'), null);
});

test('normal chat is not a command', () => {
  for (const t of [
    "How's the engine doing?", 'I was playing football all day', 'Tell me a joke', "I'm feeling tired",
    'Why is the advice Slow Down?', 'slow down', 'Can I just ignore that?', 'play a game with me',
    "I'm so lonely tonight", 'What does the road risk score mean?', 'Do you know my name?', 'rock and roll is great',
  ]) {
    assert.equal(parseCommands(t), null, t);
  }
  // "play rock and roll" stays one song, not two commands
  assert.deepEqual(parseCommands('play rock and roll').map((c) => c.query), ['rock and roll']);
});
