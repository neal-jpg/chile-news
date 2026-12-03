(function(){
  'use strict';
  var KEY = 'chileMorningPlayback';
  var audioNodes = Array.prototype.slice.call(document.querySelectorAll('.listen-audio'));
  var mini = document.getElementById('listen-mini');
  var active = null;
  var lastWrite = 0;
  var positions = {};
  try { positions = JSON.parse(localStorage.getItem(KEY)) || {}; } catch(e){}
  if (!positions || typeof positions !== 'object' || Array.isArray(positions)) positions = {};

  function clock(seconds){
    seconds = Math.max(0, Math.floor(seconds || 0));
    return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
  }
  function episodeOf(audio){ return audio.closest('[data-episode]'); }
  function persist(audio){
    if (!isFinite(audio.currentTime) || !audio.duration) return;
    var episode = episodeOf(audio);
    positions[episode.getAttribute('data-episode')] = {time: audio.ended ? 0 : audio.currentTime, rate: audio.playbackRate};
    try { localStorage.setItem(KEY, JSON.stringify(positions)); } catch(e){}
  }
  function updateMini(){
    var isListen = !!document.querySelector('[data-view="listen"].view--on');
    var visible = !!active && !active.ended && !isListen;
    mini.hidden = !visible;
    document.body.classList.toggle('listen-has-mini', visible);
    if (!active) return;
    mini.querySelector('b').textContent = episodeOf(active).getAttribute('data-episode-title');
    var button = mini.querySelector('.listen-mini__toggle');
    button.textContent = active.paused ? 'Play' : 'Pause';
    button.setAttribute('aria-label', (active.paused ? 'Play' : 'Pause') + ' podcast');
  }
  function showView(name){
    document.querySelectorAll('.nav__item').forEach(function(item){
      var on = item.getAttribute('data-nav') === name;
      item.classList.toggle('nav__item--on', on);
      item.setAttribute('aria-current', on ? 'page' : 'false');
    });
    document.querySelectorAll('.view').forEach(function(view){
      view.classList.toggle('view--on', view.getAttribute('data-view') === name);
    });
    updateMini();
  }
  function hashRoute(){
    var hash = (location.hash || '').slice(1);
    if (hash === 'listen' || hash === 'saved') showView(hash);
    else if (hash === 'news' || hash === 'events' || hash === 'music' || hash === 'articles') {
      showView('articles');
      if (hash !== 'articles') {
        document.querySelectorAll('.tab').forEach(function(tab){ tab.classList.toggle('tab--on', tab.getAttribute('data-tab') === hash); });
        document.querySelectorAll('.panel').forEach(function(panel){ panel.classList.toggle('panel--on', panel.getAttribute('data-panel') === hash); });
      }
    }
  }
  document.querySelectorAll('.nav__item').forEach(function(item){
    item.addEventListener('click', function(){
      var name = item.getAttribute('data-nav');
      var panel = document.querySelector('.tab--on');
      var hash = name === 'articles' && panel ? panel.getAttribute('data-tab') : name;
      if (history.replaceState) history.replaceState(null, '', '#' + hash);
      showView(name);
    });
  });
  window.addEventListener('hashchange', hashRoute);

  audioNodes.forEach(function(audio){
    var episode = episodeOf(audio);
    var saved = positions[episode.getAttribute('data-episode')];
    var restored = false;
    function restore(){
      if (restored || !isFinite(audio.duration)) return;
      restored = true;
      if (saved && isFinite(saved.time) && saved.time > 5 && saved.time < audio.duration - 8) {
        audio.currentTime = saved.time;
        episode.querySelector('.listen-resume').textContent = 'Resumed at ' + clock(saved.time);
      }
      if (saved && isFinite(saved.rate) && saved.rate >= .5 && saved.rate <= 2) audio.playbackRate = saved.rate;
    }
    audio.addEventListener('loadedmetadata', restore);
    if (audio.readyState >= 1) restore();
    audio.addEventListener('play', function(){
      audioNodes.forEach(function(other){ if (other !== audio) other.pause(); });
      active = audio;
      updateMini();
    });
    audio.addEventListener('pause', function(){ persist(audio); updateMini(); });
    audio.addEventListener('ended', function(){ persist(audio); updateMini(); });
    audio.addEventListener('ratechange', function(){ persist(audio); });
    audio.addEventListener('timeupdate', function(){
      if (Date.now() - lastWrite > 5000) { persist(audio); lastWrite = Date.now(); }
    });
    episode.querySelectorAll('[data-listen-time]').forEach(function(button){
      button.addEventListener('click', function(){
        var seek = Number(button.getAttribute('data-listen-time'));
        if (isFinite(audio.duration)) {
          audio.currentTime = Math.min(seek, Math.max(0, audio.duration - .1));
          episode.querySelector('.listen-resume').textContent = 'Moved to ' + clock(seek) + '. Press Play to listen.';
          persist(audio);
          audio.focus();
        }
      });
    });
  });
  mini.querySelector('.listen-mini__open').addEventListener('click', function(){
    if (history.replaceState) history.replaceState(null, '', '#listen');
    showView('listen');
    if (active) active.scrollIntoView({block:'center'});
  });
  mini.querySelector('.listen-mini__toggle').addEventListener('click', function(){
    if (!active) return;
    if (active.paused) active.play().catch(function(){}); else active.pause();
  });
  window.addEventListener('pagehide', function(){ audioNodes.forEach(persist); });
  hashRoute();
})();
