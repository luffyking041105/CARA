// YouTube helpers: recognise a pasted link / video ID, and load YouTube's official IFrame Player API once.

const ID = /^[A-Za-z0-9_-]{11}$/;

// "https://youtu.be/ID", "https://www.youtube.com/watch?v=ID&t=1", ".../shorts/ID", ".../embed/ID" or a bare ID.
export function videoIdFrom(text) {
  const s = String(text ?? '').trim();
  if (ID.test(s)) return /[A-Z]/.test(s) && /[a-z]/.test(s) ? s : null; // a bare lower-case word like "shapeofyou1" is not an ID
  let url;
  try {
    url = new URL(/^https?:\/\//i.test(s) ? s : `https://${s}`);
  } catch {
    return null;
  }
  const host = url.hostname.replace(/^(?:www|m|music)\./, '');
  let id = null;
  if (host === 'youtu.be') id = url.pathname.slice(1).split('/')[0];
  else if (host === 'youtube.com' || host === 'youtube-nocookie.com') {
    id = url.searchParams.get('v') || url.pathname.match(/^\/(?:shorts|embed|live|v)\/([^/?#]+)/)?.[1] || null;
  }
  return id && ID.test(id) ? id : null;
}

export const UNREACHABLE =
  "YouTube can't be reached from this network. Some college, office or public networks block YouTube; try home Wi-Fi or a phone hotspot.";

let apiPromise = null;
export function loadYouTubeApi() {
  if (typeof window === 'undefined') return Promise.reject(new Error('no window'));
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (apiPromise) return apiPromise;
  apiPromise = new Promise((resolve, reject) => {
    const previous = window.onYouTubeIframeAPIReady;
    const tag = document.createElement('script');
    const fail = () => {
      clearTimeout(timer);
      apiPromise = null;
      tag.remove();
      reject(new Error(UNREACHABLE));
    };
    // A network that blocks YouTube (e.g. a college or office firewall) can leave the request hanging: give up after 15 s.
    const timer = setTimeout(fail, 15000);
    window.onYouTubeIframeAPIReady = () => {
      clearTimeout(timer);
      previous?.();
      resolve(window.YT);
    };
    tag.src = 'https://www.youtube.com/iframe_api';
    tag.async = true;
    tag.onerror = fail;
    document.head.appendChild(tag);
  });
  return apiPromise;
}

// Player error codes -> plain words (https://developers.google.com/youtube/iframe_api_reference#onError)
export const PLAYER_ERRORS = {
  2: 'That is not a valid YouTube video.',
  5: 'The browser could not play this video.',
  100: 'This video was removed or is private.',
  101: 'The owner does not allow this video to play outside YouTube.',
  150: 'The owner does not allow this video to play outside YouTube.',
};
