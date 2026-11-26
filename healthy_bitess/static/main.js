const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target)}}),{threshold:.12});
document.querySelectorAll('.reveal').forEach(el=>io.observe(el));
document.querySelectorAll('[data-count]').forEach(el=>{const n=+el.dataset.count;if(!n)return;let t0=null;const step=t=>{t0=t0||t;const p=Math.min((t-t0)/900,1);el.textContent=Math.round(n*p);if(p<1)requestAnimationFrame(step)};requestAnimationFrame(step)});
const cc=document.getElementById('cc'),last=sessionStorage.getItem('cc');if(cc){if(last!==null&&last!==cc.textContent){cc.classList.add('bump')}sessionStorage.setItem('cc',cc.textContent)}
