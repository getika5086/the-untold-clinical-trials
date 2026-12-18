
(function(){
  var d = document.documentElement;
  if (!('IntersectionObserver' in window) || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  d.classList.add('js');
  var io = new IntersectionObserver(function(es){es.forEach(function(x){if(x.isIntersecting){x.target.classList.add('in');io.unobserve(x.target);}});}, {rootMargin:'0px 0px -8% 0px'});
  document.querySelectorAll('.reveal').forEach(function(el){io.observe(el);});
  var par = [].slice.call(document.querySelectorAll('[data-speed]')), ticking = false;
  function move(){
    ticking = false;
    var vh = innerHeight, on = innerWidth > 980;
    par.forEach(function(el){
      if (!on) { el.style.transform = ''; return; }
      var r = el.parentElement.getBoundingClientRect(), mid = r.top + r.height / 2 - vh / 2;
      el.style.transform = 'translate3d(0,' + (mid * parseFloat(el.dataset.speed)).toFixed(1) + 'px,0)';
    });
  }
  if (par.length) {
    addEventListener('scroll', function(){ if (!ticking) { ticking = true; requestAnimationFrame(move); } }, {passive:true});
    addEventListener('resize', move); move();
  }
})();
