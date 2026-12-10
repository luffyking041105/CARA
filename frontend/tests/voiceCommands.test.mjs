// Voice command rules (src/utils/voiceCommands.js): commands map to exactly one action; normal chat is left alone.
import test from 'node:test';
import assert from 'node:assert/strict';
import { parseCommand, parseCommands, parseConfirm, normalise, WAKE, findCommandInNoise } from '../src/utils/voiceCommands.js';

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
  assert.equal(one('check everything again').type, 'recheck'); // the same scenario again, not a new one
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

test('close the video / YouTube / music', () => {
  for (const t of ['close the video', 'Close YouTube', 'close the youtube app', 'exit the music', 'close the player', 'Cara, close it',
    'quit the music app', 'hide the video']) {
    assert.deepEqual(one(t), { type: 'media', action: 'close' }, t);
  }
  assert.equal(one('stop the video').action, 'stop');
  assert.equal(one('close cara').type, 'endDrive'); // closing CARA itself is still "end the drive"
  assert.equal(one('turn off CARA').type, 'endDrive');
});

test('commands are found inside song lyrics while media plays', () => {
  const f = (t) => findCommandInNoise(t);
  // with "CARA": the command right after it, lyrics before and after are ignored
  assert.deepEqual(f('baby baby oh cara close the video yeah yeah').commands, [{ type: 'media', action: 'close' }]);
  assert.equal(f('hey cara pause the music oh oh').commands[0].action, 'pause');
  assert.equal(f('cara next song').commands[0].action, 'next');
  assert.equal(f('la la cara volume down a bit').commands[0].delta, -15);
  assert.equal(f('cara open settings').commands[0].path, '/settings');
  assert.equal(f('dance all night cara'), null);                 // a lyric ending in "cara": not the driver
  assert.deepEqual(f('okay cara'), { wakeOnly: true });
  assert.deepEqual(f('cara how is the engine doing'), { chat: 'how is the engine doing' });
  // without "CARA": clear player controls only
  assert.equal(f('close the video').commands[0].action, 'close');
  assert.equal(f('oh yeah close youtube').commands[0].action, 'close');
  assert.equal(f('pause').commands[0].action, 'pause');
  assert.equal(f('turn the volume down').commands[0].delta, -15);
  // lyrics alone never trigger anything
  for (const t of ['i just want to play', "don't stop me now", 'take me back to the start', 'go home baby',
    'open your heart', 'next to you', 'play that funky music']) {
    assert.equal(f(t), null, t);
  }
});

test('continue after pause, and "play the song" never searches for the word "song"', () => {
  for (const t of ['continue', 'Continue the song', 'carry on', 'keep going', 'resume it', 'play again', 'unpause', 'go on']) {
    assert.deepEqual(one(t), { type: 'media', action: 'resume' }, t);
  }
  for (const t of ['play the song', 'play it', 'play this']) assert.equal(one(t).query, null, t);
  assert.equal(one('wait').action, 'pause');
  assert.equal(parseCommands('wait for me at the station'), null);
});

test('YouTube home and channels', () => {
  for (const t of ['open youtube home', 'YouTube home page', 'show trending', 'go back to youtube home']) assert.equal(one(t)?.action, 'home', t);
  assert.deepEqual(one('open the T-Series channel'), { type: 'media', action: 'channel', query: 't-series' });
  assert.equal(one("open MrBeast's channel").query, 'mrbeast');
  assert.equal(one('go to the channel of Arijit Singh').query, 'arijit singh');
  assert.equal(one('open channel mr beast on youtube').query, 'mr beast');
  assert.equal(one('open youtube').path, '/apps/youtube');   // the YouTube screen (its home loads there)
});

test('a new scenario only when asked for one; "check again" keeps the same scenario', () => {
  assert.equal(one('new scenario').type, 'scenario');
  assert.equal(one('give me another scenario').type, 'scenario');
  for (const t of ['check again', 'Can you check again?', 'recheck', 'check everything again', 'assess the situation']) {
    assert.equal(one(t)?.type, 'recheck', t);
  }
});

test('song lyrics with "kara" never trigger big commands or chat', () => {
  const f = (t) => findCommandInNoise(t);
  // lyrics around the word "kara" (Hindi / Tamil songs): nothing for CARA
  for (const t of ['pyaar kara new scenario baby', 'dil kara sign out of my heart', 'tum kara do na yeah yeah',
    'oh oh kara new scenario', 'mera dil kara']) {
    assert.equal(f(t), null, t);
  }
  // the driver saying exactly "CARA, new scenario" over the music still works
  assert.equal(f('cara new scenario').commands[0].type, 'scenario');
  assert.equal(f('hey cara sign out').commands[0].type, 'signout');
  // small, harmless commands after "CARA" still work with lyrics around them
  assert.equal(f('la la cara pause the music oh').commands[0].action, 'pause');
  // chat over music only when the sentence starts with "CARA"
  assert.deepEqual(f('cara how is the engine'), { chat: 'how is the engine' });
  assert.equal(f('baby kara how is the engine'), null);
  assert.deepEqual(f('cara'), { wakeOnly: true });
});
