// CARA's voice commands: a FIXED rule list (no LLM) that turns what the driver says into one known action.
//   "open settings", "increase the pitch", "play Shape of You", "search YouTube for cat videos", "pause", "next song",
//   "volume up", "new scenario", "sign out" ... Anything that is not a command goes to CARA's normal conversation.
// "open settings and increase the pitch" is split into two commands when every part is a command.
// Each pattern is anchored to the whole sentence so ordinary chat ("I was playing football") is never hijacked.

export const WAKE = /\b(?:cara|kara|carra|karra|carah)\b/i;

const ORD = {
  first: 0, '1st': 0, one: 0, '1': 0,
  second: 1, '2nd': 1, two: 1, '2': 1,
  third: 2, '3rd': 2, three: 2, '3': 2,
  fourth: 3, '4th': 3, four: 3, '4': 3,
  fifth: 4, '5th': 4, five: 4, '5': 4,
  sixth: 5, '6th': 5, six: 5, '6': 5,
  seventh: 6, '7th': 6, seven: 6, '7': 6,
  eighth: 7, '8th': 7, eight: 7, '8': 7,
  last: -1,
};
const ORD_RE = Object.keys(ORD).join('|');

// Screens, by the words a driver might use for them. `focus` also highlights a part on that screen.
export const PAGES = [
  { path: '/overview', label: 'the Overview', words: ['overview', 'home', 'home page', 'home screen', 'dashboard', 'cockpit', 'main page', 'main screen'] },
  { path: '/', label: 'the start page', words: ['start page', 'start screen', 'welcome page', 'welcome screen'] },
  { path: '/vehicle-twin', label: 'the Vehicle Twin', words: ['vehicle twin', 'vehicle', 'car twin', 'car', 'my car', 'vehicle health', 'car health'] },
  { path: '/driver-twin', label: 'the Driver Twin', words: ['driver twin', 'driver', 'wellness', 'driver wellness', 'my wellness'] },
  { path: '/env-twin', label: 'the Environment Twin', words: ['environment twin', 'environmental twin', 'environment', 'env twin', 'road', 'weather', 'road conditions', 'road risk'] },
  { path: '/decision-engine', label: 'the Decision Engine', words: ['decision engine', 'decisions', 'decision', 'rules', 'what if', 'sandbox'] },
  { path: '/recommendations', label: 'Recommendations', words: ['recommendations', 'recommendation', 'advice', 'history', 'my history', 'assessments', 'past assessments'] },
  { path: '/assistant', label: 'the Conversation page', words: ['conversation', 'conversation assistant', 'assistant', 'chat', 'transcript', 'conversation page'] },
  { path: '/insights', label: 'Journey Insights', words: ['insights', 'journey insights', 'journey', 'trends', 'statistics', 'stats'] },
  { path: '/settings', label: 'Settings', words: ['settings', 'setting', 'preferences', 'options', 'voice settings'] },
  { path: '/profile', label: 'your profile', words: ['profile', 'my profile', 'account', 'my account'] },
  { path: '/apps', label: 'Apps', words: ['apps', 'applications', 'my apps', 'app list'] },
  { path: '/apps/youtube', label: 'YouTube', words: ['youtube', 'you tube'] },
  { path: '/apps/music', label: 'Music', words: ['music', 'music app', 'music player', 'songs', 'amazon music'] },
];
const PARTS = { engine: 'engine', battery: 'battery', brakes: 'brakes', brake: 'brakes', tyres: 'tires', tires: 'tires', tyre: 'tires', tire: 'tires' };

function pageFor(target) {
  const full = target.replace(/^(?:the|my)\s+/, '');
  // "start page" is a name of its own; otherwise "settings page" = "settings"
  const t = PAGES.some((x) => x.words.includes(full)) ? full : full.replace(/\s+(?:page|screen|tab|app|section|panel)$/, '');
  const p = PAGES.find((x) => x.words.includes(t));
  if (p) return { type: 'navigate', path: p.path, label: p.label };
  const part = PARTS[t];
  if (part) return { type: 'navigate', path: '/vehicle-twin', label: `the ${t}`, part };
  return null;
}

const clean = (text) => String(text ?? '')
  .toLowerCase()
  .replace(/[’`]/g, "'")
  .replace(/[^\p{L}\p{N}'%.\s-]/gu, ' ')
  .replace(/(\D)\.|\.(\D|$)/g, '$1 $2')
  .replace(/\s+/g, ' ')
  .trim();

export function normalise(text) {
  let t = clean(text);
  t = t.replace(/^(?:(?:hey|hi|hello|ok|okay|yo)\s+)?(?:cara|kara|carra|karra|carah)\b\s*/, '');
  for (let i = 0; i < 3; i += 1) {
    t = t.replace(/^(?:please|can you|could you|would you|will you|can u|i want you to|i'd like you to|i would like you to|i want to|i'd like to|i would like to|let's|lets|just|now|go ahead and)\s+/, '');
  }
  // "close CARA" / "turn off CARA": here "CARA" is what to close, not a wake word at the end
  if (/^(?:stop|turn off|shut down|close|exit|quit) (?:cara|kara|carra|karra|carah)$/.test(t)) return t.replace(/\S+$/, 'cara');
  t = t.replace(/(?:\s+(?:please|for me|now|thanks|thank you|cara))+$/, '');
  return t.trim();
}

const GAMES = /^(?:a game|games?|with me|along|nice|fair|i spy|twenty questions|20 questions|a trick|it cool|it safe|dead)\b/;

function parsePlay(rest) {
  let q = rest.trim();
  let kind = 'music';
  let app = null;
  const where = q.match(/\s+(?:on|from|in|using)\s+(youtube|you tube|the music app|music app|music|amazon music)$/);
  if (where) {
    q = q.slice(0, where.index);
    app = /tube/.test(where[1]) ? 'youtube' : 'music';
    kind = app === 'youtube' ? 'video' : 'music';
  }
  let m;
  if ((m = q.match(/^(?:some\s+)?(?:songs?|music|tracks?)\s+(?:by|from|of)\s+(.+)$/))) {
    return { type: 'media', action: 'play', query: `${m[1]} songs`, kind: 'music', app: app ?? 'music' };
  }
  if ((m = q.match(/^(?:the\s+|a\s+)?(?:music\s+video|video|videos|clip)\s+(?:of|for|about|called)?\s*(.+)$/))) {
    return { type: 'media', action: 'play', query: m[1], kind: 'video', app: 'youtube' };
  }
  if ((m = q.match(/^(?:the\s+|a\s+)?(?:song|track|tune)\s+(?:called\s+)?(.+)$/))) {
    return { type: 'media', action: 'play', query: m[1], kind: 'music', app: app ?? 'music' };
  }
  if (/^(?:some\s+|a\s+)?(?:music|songs?|something|tunes|my music|the music|it|the video|video|youtube|that|this|again|it again|the song|this song|that song|the track|this video|that video)?$/.test(q)) {
    return { type: 'media', action: 'play', query: null, kind, app };
  }
  if (GAMES.test(q)) return null;
  if (/\bvideos?\b/.test(q)) kind = 'video';
  return { type: 'media', action: 'play', query: q.replace(/^(?:some|the)\s+/, ''), kind, app: app ?? (kind === 'video' ? 'youtube' : 'music') };
}

const RULES = [
  // ---- My YouTube (after "Sign in with Google")
  [/^(?:(?:open|show(?: me)?|go to|list|what are)\s+)?(?:my|the)\s+(?:youtube\s+|you tube\s+)?subscriptions?(?: on youtube)?$|^(?:which|what) channels? (?:am i|do i) (?:subscribed to|follow)$/, () => ({ type: 'media', action: 'mine', what: 'subscriptions' })],
  [/^(?:(?:open|show(?: me)?|go to|list)\s+)?my\s+(?:youtube\s+|you tube\s+)?playlists$/, () => ({ type: 'media', action: 'mine', what: 'playlists' })],
  [/^(?:(?:open|show(?: me)?|go to)\s+)?(?:my\s+)?liked videos$|^(?:open|show(?: me)?)\s+(?:the\s+)?videos i liked$/, () => ({ type: 'media', action: 'mine', what: 'liked' })],
  [/^play (?:my\s+)?liked videos$|^play (?:the\s+)?videos i liked$/, () => ({ type: 'media', action: 'mine', what: 'liked', play: true })],
  [/^(open|show(?: me)?|play)\s+my\s+(.+?)\s+playlist$|^(open|show(?: me)?|play)\s+(?:my\s+)?playlist\s+(?:called\s+|named\s+)?(.+)$/, (m) => ({ type: 'media', action: 'myPlaylist', name: m[2] ?? m[4], play: (m[1] ?? m[3]) === 'play' })],
  [/^(?:sign|log)\s+(?:me\s+)?(?:in|into|in to)\s+(?:youtube|you tube|google)(?: account)?$|^connect (?:my )?(?:youtube|you tube|google)(?: account)?$/, () => ({ type: 'media', action: 'googleSignIn' })],
  [/^(?:sign|log)\s+(?:me\s+)?out\s+of\s+(?:youtube|you tube|google)(?: account)?$|^disconnect (?:my )?(?:youtube|you tube|google)(?: account)?$/, () => ({ type: 'media', action: 'googleSignOut' })],
  // ---- YouTube: home page and channels
  [/^(?:(?:open|show(?: me)?|go to|back to|go back to)\s+)?(?:the\s+)?(?:youtube|you tube)\s+(?:home|home page|homepage|main page|front page)$|^(?:open|show(?: me)?)\s+(?:what'?s\s+)?trending(?: on youtube| videos)?$/, () => ({ type: 'media', action: 'home' })],
  [/^(?:open|show(?: me)?|go to|take me to|play|visit|find)\s+(?:the\s+)?(?:youtube\s+|you tube\s+)?channel\s+(?:of\s+|called\s+|named\s+|for\s+)?(.+?)(?:\s+on\s+(?:youtube|you tube))?$/, (m) => ({ type: 'media', action: 'channel', query: m[1] })],
  [/^(?:open|show(?: me)?|go to|take me to|play|visit|find)\s+(?:the\s+)?(.+?)(?:'s)?\s+(?:youtube\s+|you tube\s+)?channel(?:\s+on\s+(?:youtube|you tube))?$/, (m) => ({ type: 'media', action: 'channel', query: m[1] })],
  // ---- media: which result to play
  [new RegExp(`^(?:play|choose|pick|select|open|start)\\s+(?:the\\s+)?(?:number\\s+)?(${ORD_RE})(?:\\s+(?:one|video|song|result|option))?$`), (m) => ({ type: 'media', action: 'pick', index: ORD[m[1]] })],
  [new RegExp(`^(?:the\\s+)?(${ORD_RE})\\s+(?:one|video|song|result|option)$`), (m) => ({ type: 'media', action: 'pick', index: ORD[m[1]] })],
  // ---- media controls
  [/^(?:close|exit|quit|hide|shut|shut down|leave|get out of)\s+(?:the |this |my )?(?:video|videos|youtube|you tube|music|song|player|video player|music player|youtube app|you tube app|music app|app|media)$|^(?:close|hide) (?:it|this|that)$/, () => ({ type: 'media', action: 'close' })],
  [/^(?:pause|pose|paws|pause it|hold on|hold it|wait|pause (?:the |this )?(?:music|video|song|youtube|playback|track)|stop for a (?:moment|second|bit))$/, () => ({ type: 'media', action: 'pause' })],
  [/^(?:stop|stop it|stop (?:the |this )?(?:music|video|song|playing|playback|youtube|track)|turn off (?:the )?(?:music|video))$/, () => ({ type: 'media', action: 'stop' })],
  [/^(?:resume|unpause|un pause|continue|continue playing|keep playing|keep going|carry on|go on|go ahead and play|play|play on|start playing|start again|play again|resume (?:it|the (?:music|video|song|playback|track)|playing|playback)|continue (?:it|the (?:music|video|song|track)|with the (?:music|video|song))|unpause (?:it|the (?:music|video|song)))$/, () => ({ type: 'media', action: 'resume' })],
  [/^(?:next|skip|next (?:one|song|video|track)|skip (?:this|it|this one|the song|this song|this video|the video|this track)|play (?:the )?next(?: one| song| video| track)?)$/, () => ({ type: 'media', action: 'next' })],
  [/^(?:previous|previous (?:one|song|video|track)|play (?:the )?previous(?: one| song| video| track)?|last (?:song|video|track))$/, () => ({ type: 'media', action: 'prev' })],
  [/^(?:restart|replay|play (?:it|this|that) again|start (?:it|the song|the video|this) (?:again|over)|from the (?:start|beginning))$/, () => ({ type: 'media', action: 'restart' })],
  [/^(?:(?:turn|crank) (?:it |the volume |the music |the video |the sound |this )?up|turn up (?:the )?(?:volume|music|video|sound)|volume up|louder|increase (?:the )?volume|raise (?:the )?volume|make it louder)(?: a (?:bit|little|lot))?$/, () => ({ type: 'media', action: 'volume', delta: 15 })],
  [/^(?:turn (?:it |the volume |the music |the video |the sound |this )?down|turn down (?:the )?(?:volume|music|video|sound)|volume down|quieter|softer|decrease (?:the )?volume|lower (?:the )?volume|reduce (?:the )?volume|make it quieter)(?: a (?:bit|little|lot))?$/, () => ({ type: 'media', action: 'volume', delta: -15 })],
  [/^(?:(?:set|change|put|turn) (?:the )?volume (?:to|at)|volume(?: to)?) (\d{1,3})(?:\s*(?:percent|%))?$/, (m) => ({ type: 'media', action: 'volume', value: Math.min(100, Number(m[1])) })],
  [/^(?:mute|mute (?:it|the (?:music|video|sound|youtube))|silence the (?:music|video))$/, () => ({ type: 'media', action: 'mute', on: true })],
  [/^(?:unmute|unmute (?:it|the (?:music|video|sound|youtube))|sound on)$/, () => ({ type: 'media', action: 'mute', on: false })],
  [/^(?:full ?screen|make (?:it|the video|the player) (?:bigger|larger|big|full ?screen)|expand (?:the )?(?:video|player)|bigger video|maximi[sz]e(?: the)?(?: video| player)?)$/, () => ({ type: 'media', action: 'size', size: 'large' })],
  [/^(?:make (?:it|the video|the player) (?:smaller|small)|minimi[sz]e(?: the)?(?: video| player)?|smaller video|exit full ?screen|shrink (?:the )?(?:video|player))$/, () => ({ type: 'media', action: 'size', size: 'small' })],
  [/^(?:(?:what'?s|what is) (?:this|playing|this song|the song|this video|the video|on)|(?:what|which) song is (?:this|playing)|name (?:of )?(?:this|the) song|what am i (?:listening to|watching))$/, () => ({ type: 'media', action: 'nowPlaying' })],
  // ---- YouTube search (shows results; "play the second one" then picks)
  [/^search (?:on )?(?:youtube |you tube )?(?:for )?(.+?)(?: (?:on|in) (?:youtube|you tube))?$/, (m) => ({ type: 'media', action: 'search', query: m[1], kind: /\b(?:songs?|music)\b/.test(m[1]) ? 'music' : 'video' })],
  [/^(?:look up|find|look for|show me) (.+?) (?:on|in) (?:youtube|you tube)$/, (m) => ({ type: 'media', action: 'search', query: m[1], kind: 'video' })],
  [/^(?:find|look for|show me) (.+ (?:videos?|songs?|music))$/, (m) => ({ type: 'media', action: 'search', query: m[1], kind: /videos?$/.test(m[1]) ? 'video' : 'music' })],
  // ---- play something
  [/^(?:play|put on|start playing|listen to|hear|i want to hear|i want to listen to|watch|i want to watch|play me)\s+(.+)$/, (m) => parsePlay(m[1])],
  // ---- CARA's voice (saved to the profile)
  [/^(?:increase|raise|turn up|higher|boost|up)\s+(?:the\s+|your\s+)?(?:voice\s+)?pitch(?: a (?:bit|little|lot))?$|^(?:voice\s+)?pitch up$|^make (?:your|the) voice higher(?: pitched)?$|^higher (?:voice|pitch)$|^speak (?:in )?a higher (?:voice|pitch)$/, () => ({ type: 'setting', key: 'voice_pitch', delta: 0.1 })],
  [/^(?:decrease|lower|reduce|turn down|drop)\s+(?:the\s+|your\s+)?(?:voice\s+)?pitch(?: a (?:bit|little|lot))?$|^(?:voice\s+)?pitch down$|^make (?:your|the) voice (?:lower|deeper)(?: pitched)?$|^(?:lower|deeper) (?:voice|pitch)$|^speak (?:in )?a (?:lower|deeper) (?:voice|pitch)$/, () => ({ type: 'setting', key: 'voice_pitch', delta: -0.1 })],
  [/^(?:set|change|put) (?:the |your )?(?:voice )?pitch to (\d+(?:\.\d+)?)(?:\s*(?:percent|%))?$/, (m) => ({ type: 'setting', key: 'voice_pitch', value: Number(m[1]) > 3 ? Number(m[1]) / 100 : Number(m[1]) }) ],
  [/^(?:speak|talk)\s+(?:a (?:bit|little)\s+)?(?:faster|quicker|more quickly)$|^(?:increase|raise|turn up)\s+(?:the |your )?(?:voice |speaking |talking )?(?:speed|rate)$|^speed up (?:your )?(?:voice|speech|talking)$|^(?:voice |speaking )?(?:speed|rate) up$/, () => ({ type: 'setting', key: 'voice_rate', delta: 0.1 })],
  [/^(?:speak|talk)\s+(?:a (?:bit|little)\s+)?(?:slower|more slowly|slowly)$|^(?:decrease|lower|reduce|turn down)\s+(?:the |your )?(?:voice |speaking |talking )?(?:speed|rate)$|^slow down (?:your )?(?:voice|speech|talking)$|^(?:voice |speaking )?(?:speed|rate) down$/, () => ({ type: 'setting', key: 'voice_rate', delta: -0.1 })],
  [/^(?:set|change|put) (?:the |your )?(?:voice |speaking )?(?:speed|rate) to (\d+(?:\.\d+)?)(?:\s*(?:percent|%))?$/, (m) => ({ type: 'setting', key: 'voice_rate', value: Number(m[1]) > 3 ? Number(m[1]) / 100 : Number(m[1]) })],
  [/^reset (?:the |your )?(?:voice|voice settings|pitch|speed|pitch and speed)$/, () => ({ type: 'setting', key: 'voice_reset' })],
  [/^(?:change|switch|try|use) (?:your |the |a )?(?:different |another |next |new )?voice$|^(?:next|another|different|new) voice$/, () => ({ type: 'voice', action: 'next' })],
  [/^(?:stop talking|be quiet|quiet|shut up|shush|enough)$/, () => ({ type: 'voice', action: 'silence' })],
  [/^(?:turn off|disable|switch off) (?:your )?(?:voice|voice replies|speech)$|^voice (?:replies )?off$/, () => ({ type: 'setting', key: 'voice_replies', value: false })],
  [/^(?:turn on|enable|switch on) (?:your )?(?:voice|voice replies|speech)$|^voice (?:replies )?on$/, () => ({ type: 'setting', key: 'voice_replies', value: true })],
  [/^(?:turn on|enable|switch on|start) (?:auto ?save|saving(?: my)? (?:assessments|history|drives))$|^save my (?:assessments|history|drives)$/, () => ({ type: 'setting', key: 'auto_save', value: true })],
  [/^(?:turn off|disable|switch off|stop) (?:auto ?save|saving(?: my)? (?:assessments|history|drives))$|^(?:don'?t|do not) save my (?:assessments|history|drives)$/, () => ({ type: 'setting', key: 'auto_save', value: false })],
  [/^(?:turn on|enable|switch on|show) (?:the )?(?:llm |written )?explanations(?: by default)?$/, () => ({ type: 'setting', key: 'explain_default', value: true })],
  [/^(?:turn off|disable|switch off|hide) (?:the )?(?:llm |written )?explanations(?: by default)?$/, () => ({ type: 'setting', key: 'explain_default', value: false })],
  [/^(?:only )?notify me (?:only )?(?:about|for|of) (?:emergencies|emergency alerts?)(?: only)?$|^(?:turn off|disable|mute) (?:the )?notifications$/, () => ({ type: 'setting', key: 'notify_min_priority', value: 1 })],
  [/^notify me (?:about|for|of) (?:everything|all(?: advice)?|all recommendations)$|^(?:turn on|enable) all notifications$/, () => ({ type: 'setting', key: 'notify_min_priority', value: 5 })],
  [/^set (?:the )?notifications? (?:level )?to (?:level )?([1-5])$/, (m) => ({ type: 'setting', key: 'notify_min_priority', value: Number(m[1]) })],
  // ---- assessment, session, account
  [/^(?:new|another|next|different|random) scenario$|^(?:give me|load|start|try|run|show me) (?:a )?(?:new|another|different|random) scenario$|^(?:assess|check|re-?check|re-?assess) (?:everything|again|the situation|the car)(?: again)?$|^(?:re-?check|re-?assess)$/, () => ({ type: 'scenario' })],
  [/^(?:sign|log) ?(?:me )?out$|^logout$/, () => ({ type: 'signout' })],
  [/^(?:stop|end|finish|exit|close) (?:the )?(?:drive|driving|trip|journey|session)$|^(?:stop|turn off|shut down|close) cara$|^i'?m done driving$/, () => ({ type: 'endDrive' })],
  [/^(?:change|set|update) my (?:display )?name to (.+)$|^call me (.+)$/, (m) => ({ type: 'profile', field: 'display_name', value: m[1] ?? m[2] })],
  [/^(?:change|set|update|rename) (?:my |the )?(?:vehicle|car)(?:'s)? name to (.+)$|^(?:rename|call) my (?:car|vehicle) (.+)$/, (m) => ({ type: 'profile', field: 'vehicle_name', value: m[1] ?? m[2] })],
  [/^(?:clear|delete|erase|wipe) (?:all )?(?:of )?my (?:history|assessments|saved assessments|data)$/, () => ({ type: 'clearHistory' })],
  [/^(?:help|what can (?:i|you) (?:say|do|ask)|what (?:are|r) (?:the |your )?(?:voice )?commands|(?:voice )?commands|list (?:the )?commands|show (?:me )?(?:the )?(?:voice )?commands)$/, () => ({ type: 'help' })],
  [/^(?:go back|back|previous page|go to the previous page)$/, () => ({ type: 'back' })],
  [/^scroll (down|up)(?: a (?:bit|little|lot))?$|^(?:go|page) (down|up)$/, (m) => ({ type: 'scroll', dir: m[1] ?? m[2] })],
  [/^scroll to the (top|bottom)$|^(?:go to the )?(top|bottom) of (?:the )?page$/, (m) => ({ type: 'scroll', dir: m[1] ?? m[2] })],
  // ---- open a screen ("open settings", "show me the engine", or just "settings")
  [/^(?:open|go to|goto|show(?: me)?|take me to|navigate to|switch to|bring up|launch|display|view)\s+(?:the\s+|my\s+)?(.+)$/, (m) => pageFor(m[1])],
  [/^(.+)$/, (m) => pageFor(m[1])],
];

function parseOne(t) {
  for (const [re, make] of RULES) {
    const m = t.match(re);
    if (m) {
      const cmd = make(m);
      if (cmd) return cmd;
    }
  }
  return null;
}

// Returns a list of commands, or null when the sentence is not a command (then CARA just talks).
export function parseCommands(text) {
  const t = normalise(text);
  if (!t) return null;
  const parts = t.split(/\s+(?:and then|and also|and|then)\s+/).map(normalise).filter(Boolean);
  if (parts.length > 1) {
    const cmds = parts.map(parseOne);
    if (cmds.every(Boolean)) return cmds;
  }
  const one = parseOne(t);
  return one ? [one] : null;
}

export const parseCommand = (text) => parseCommands(text)?.[0] ?? null;

// While a song or video plays, the microphone also hears it, so what comes back can be
// "...lyrics... cara close the video ...lyrics". This finds the driver's request inside such a transcript:
//   * after the LAST "CARA": the longest run of words that is a whole command (a command right after "CARA" wins);
//     if no command is found, the words after "CARA" are something to say to CARA (chat);
//   * without "CARA": only clear player controls count ("close the video", "pause", "next song", "volume down"),
//     so the song's own words ("stop", "play", "go back") never trigger anything.
// Returns { commands, text } | { chat: text } | { wakeOnly: true } | null (nothing for CARA in it).
const WAKE_WORD = /^(?:cara|kara|carra|karra|carah)$/;
const PLAYER_CONTROLS = new Set(['pause', 'stop', 'close', 'next', 'prev', 'volume', 'mute']);
const SINGLE_WORD_CONTROLS = new Set(['pause', 'mute']);
const MAX_WORDS = 12;

export function findCommandInNoise(text) {
  const words = clean(text).split(' ').filter(Boolean);
  if (!words.length) return null;
  let wake = -1;
  words.forEach((w, i) => { if (WAKE_WORD.test(w)) wake = i; });
  if (wake >= 0) {
    const after = words.slice(wake + 1, wake + 1 + MAX_WORDS);
    if (!normalise(after.join(' '))) return { wakeOnly: true };
    for (let n = after.length; n >= 1; n -= 1) {
      const t = after.slice(0, n).join(' ');
      const commands = parseCommands(t);
      if (commands) return { commands, text: t };
    }
    return { chat: after.join(' ') };
  }
  const isControl = (cmds) => cmds?.every((c) => c.type === 'media' && PLAYER_CONTROLS.has(c.action));
  for (let n = Math.min(6, words.length); n >= 1; n -= 1) {
    for (let i = 0; i + n <= words.length; i += 1) {
      const t = words.slice(i, i + n).join(' ');
      if (n === 1 && !SINGLE_WORD_CONTROLS.has(t)) continue;
      const commands = parseCommands(t);
      if (isControl(commands)) return { commands, text: t };
    }
  }
  return null;
}

export function parseConfirm(text) {
  const t = normalise(text);
  if (/^(?:yes|yeah|yep|yup|sure|confirm|do it|go ahead|ok|okay|yes (?:please|clear it|do it|delete it|go ahead))$/.test(t)) return true;
  if (/^(?:no|nope|cancel|don'?t|never ?mind|stop|keep it|no thanks)$/.test(t)) return false;
  return null;
}

// Shown on the Settings page and read out (in short) when the driver asks for help.
export const COMMAND_HELP = [
  { group: 'Screens', examples: ['Open settings', 'Go to the Vehicle Twin', 'Show me the engine', 'Open YouTube', 'Go back', 'Scroll down'] },
  { group: 'YouTube and music', examples: ['Play Shape of You', 'Play the video of Kerala travel on YouTube', 'Search YouTube for cricket highlights', 'Play the second one', 'Pause / Continue / Stop', 'Open YouTube home', 'Open the T-Series channel', 'Show my subscriptions', 'Play my liked videos', 'Open my Drive playlist', 'Close the video / Close YouTube', 'Next song / Previous song', 'Volume up / Set volume to 40', 'Make the video bigger', "What's playing?"] },
  { group: "CARA's voice", examples: ['Increase the pitch', 'Speak slower', 'Change your voice', 'Reset your voice', 'Stop talking'] },
  { group: 'Settings', examples: ['Turn on auto save', 'Turn off explanations', 'Notify me about emergencies only', 'Open settings and increase the pitch'] },
  { group: 'Drive', examples: ['New scenario', 'Check everything again', 'Call me Asha', 'Rename my car to Blue Bolt', 'Clear my history', 'End the drive', 'Sign out'] },
];
