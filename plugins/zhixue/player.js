export function seekToEvidence(video, seconds) {
  const apply = () => {
    video.currentTime = Math.min(seconds, video.duration);
    video.scrollIntoView({ block: 'nearest' });
    video.focus({ preventScroll: true });
  };
  if (video.readyState >= 1) apply();
  else {
    video.addEventListener('loadedmetadata', apply, { once: true });
    video.load();
  }
}

if (typeof document !== 'undefined') {
  const player = document.querySelector('video[data-course-player]');
  const navigate = hash => {
    const match = hash.match(/^#t=(\d+(?:\.\d+)?)$/);
    if (player && match) seekToEvidence(player, Number(match[1]));
  };
  document.addEventListener('click', event => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest('a[href^="#t="]');
    if (!link || !player) return;
    event.preventDefault();
    history.replaceState(null, '', link.hash);
    navigate(link.hash);
  });
  window.addEventListener('hashchange', () => navigate(location.hash));
  navigate(location.hash);
}
