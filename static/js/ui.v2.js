// ui.v2.js — v2 UI 交互（加载于 app.v8.js 之后）
// Task 1 范围：设置弹层 / 播放条更多弹层的开关、A-B 控件自动展开弹层、
// 播放条封面点击在控制层与可视化层之间切换（沿用 switchPlayerPanel）。
// 后续任务（songmenu / queue / kbd / mini / mobile）在此文件扩展。
(function () {
  'use strict';

  var POPS = ['settingsPop', 'playerMorePop'];

  function isOpen(id) {
    var p = document.getElementById(id);
    return !!p && !p.hasAttribute('hidden');
  }

  function openPop(id) {
    var p = document.getElementById(id);
    if (!p) return;
    p.removeAttribute('hidden');
    POPS.forEach(function (other) {
      if (other === id) return;
      var o = document.getElementById(other);
      if (o) o.setAttribute('hidden', '');
    });
  }

  function closePops() {
    POPS.forEach(function (id) {
      var p = document.getElementById(id);
      if (p) p.setAttribute('hidden', '');
    });
  }

  function toggleSettings(popId) {
    if (isOpen(popId)) closePops();
    else openPop(popId);
  }

  // 点击弹层 / 开关按钮之外的区域关闭所有弹层
  document.addEventListener('click', function (e) {
    if (e.target && e.target.closest &&
        e.target.closest('#settingsPop, #playerMorePop, #settingsBtn, #moreBtn')) return;
    closePops();
  });

  // Escape 关闭
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closePops();
  });

  // A-B 控件（btnABLoop/btnSetA/btnSetB）点击时先展开更多弹层，
  // 再让 app.v8.js 自己的处理器运行——document 捕获阶段先于按钮上的监听器。
  document.addEventListener('click', function (e) {
    if (e.target && e.target.closest &&
        e.target.closest('#btnABLoop, #btnSetA, #btnSetB')) {
      openPop('playerMorePop');
    }
  }, true);

  function bindToggle(btnId, popId) {
    var b = document.getElementById(btnId);
    if (b) b.addEventListener('click', function () { toggleSettings(popId); });
  }
  bindToggle('settingsBtn', 'settingsPop');
  bindToggle('moreBtn', 'playerMorePop');

  // 播放条封面点击：控制层 <-> 可视化层（旧滑动面板机制收编为两层切换）
  function flipPanel() {
    if (typeof window.switchPlayerPanel !== 'function') return;
    var cur = (typeof window.currentPlayerPanel === 'number') ? window.currentPlayerPanel : 0;
    window.switchPlayerPanel((cur + 1) % 2);
  }
  ['nowCover', 'vizCover'].forEach(function (id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener('click', flipPanel);
  });

  window.UIv2 = {
    toggleSettings: toggleSettings,
    openPop: openPop,
    closePops: closePops
  };
})();
