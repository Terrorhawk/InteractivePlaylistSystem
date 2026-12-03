// Local canvas effects. No work outside a visible celebration; fixed resource limits.
function createFireworks(canvas) {
  const ctx=canvas.getContext('2d'), reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const colors=['#ffcc55','#ff4466','#55aaff','#66ffaa','#cc88ff','#ffffff'];
  const defaults={light:{fps:20,scale:50,explosion_size:100,rocket_size:100,spark_size:100,spark_brightness:100,particles:32,max_particles:64,max_rockets:2,interval:2300},original:{fps:25,scale:60,explosion_size:100,rocket_size:100,spark_size:100,spark_brightness:100,particles:50,max_particles:250,max_rockets:2,interval:1400}};
  let active=false, frame=0, last=null, next=0, particles=[],rockets=[],doubleBurst=false,mode='light',options=defaults.light,signature='';
  let width=0,height=0;
  const random=(a,b)=>a+Math.random()*(b-a);
  function clear(){particles=[];rockets=[];ctx.globalAlpha=1;ctx.clearRect(0,0,canvas.width,canvas.height);last=null;next=0;doubleBurst=false;}
  function resize(){
    const scale=options.scale/100;
    const w=Math.max(1,Math.round(innerWidth*scale)),h=Math.max(1,Math.round(innerHeight*scale));
    if(w!==width||h!==height){width=canvas.width=w;height=canvas.height=h;clear();}
  }
  function explode(x,y,color){
    const count=Math.min(options.particles,options.max_particles-particles.length),hue=Math.floor(Math.random()*360);
    for(let i=0;i<count;i++){
      const angle=Math.PI*2*i/count, speed=(mode==='light'?random(110,340)*Math.min(width,height)/720:random(.8,3.8)*Math.min(width,height)/540)*options.explosion_size/100;
      particles.push({x,y,vx:Math.cos(angle)*speed,vy:Math.sin(angle)*speed,life:mode==='light'?1.8:1,decay:random(.012,.022),color:mode==='light'?`hsl(${(hue+(i%3)*45)%360} 100% 70%)`:color});
    }
  }
  function animate(time){
    if(!active)return;
    if(document.hidden||reduced.matches){stop();return;}
    frame=requestAnimationFrame(animate);
    if(last!==null&&time-last<1000/options.fps)return;
    const dt=last===null?1:Math.min(3,(time-last)/40);last=time;
    if(mode==='original'){
      ctx.globalCompositeOperation='destination-out';ctx.fillStyle='rgba(0,0,0,0.22)';ctx.fillRect(0,0,width,height);ctx.globalCompositeOperation='source-over';
    }else ctx.clearRect(0,0,width,height);
    if(time>=next){
      if(mode==='original'){
        if(rockets.length<options.max_rockets)rockets.push({x:random(width*.1,width*.9),y:height,target:random(height*.1,height*.6),vx:random(-.5,.5),speed:random(5,8)*height/540,color:colors[Math.floor(Math.random()*colors.length)]});
        next=time+random(options.interval*.6,options.interval*1.4);
      }else if(particles.length===0){
        const count=doubleBurst?options.max_rockets:1;doubleBurst=!doubleBurst;
        for(let i=0;i<count;i++)explode(random(width*.12,width*.88),random(height*.12,height*.67),colors[Math.floor(Math.random()*colors.length)]);
        next=time+options.interval;
      }
    }
    ctx.lineWidth=1.5*options.rocket_size/100;
    for(let i=rockets.length-1;i>=0;i--){
      const r=rockets[i];ctx.strokeStyle=r.color;ctx.beginPath();ctx.moveTo(r.x,r.y+8*options.rocket_size/100);r.x+=r.vx*dt;r.y-=r.speed*dt;ctx.lineTo(r.x,r.y);ctx.stroke();
      if(r.y<=r.target){explode(r.x,r.y,r.color);rockets.splice(i,1);}
    }
    for(let i=particles.length-1;i>=0;i--){
      const p=particles[i],oldX=p.x,oldY=p.y;if(mode==='light'){p.x+=p.vx*dt/25;p.y+=p.vy*dt/25;p.vy+=35*dt/25;p.life-=dt/25;}
      else{p.x+=p.vx*dt;p.y+=p.vy*dt;p.vx*=Math.pow(.985,dt);p.vy*=Math.pow(.985,dt);p.vy+=.045*dt;p.life-=p.decay*dt;}
      if(p.life<=0){particles.splice(i,1);continue;}
      // Higher brightness keeps each spark opaque longer, then still fades to zero.
      ctx.globalAlpha=Math.min(1,Math.max(0,p.life/(mode==='light'?1.8:1))*options.spark_brightness/100);
      if(mode==='original'){ctx.strokeStyle=p.color;ctx.lineWidth=1.2*options.spark_size/100;ctx.beginPath();ctx.moveTo(oldX,oldY);ctx.lineTo(p.x,p.y);ctx.stroke();}
      else{ctx.fillStyle=p.color;ctx.beginPath();ctx.arc(p.x,p.y,Math.max(1.5,3*Math.min(width,height)/720)*options.spark_size/100,0,Math.PI*2);ctx.fill();}
    }
    ctx.globalAlpha=1;
  }
  function stop(){active=false;cancelAnimationFrame(frame);frame=0;clear();}
  function update(enabled,kind='light',settings){
    if(!ctx)return;
    if(!enabled||document.hidden||reduced.matches){if(active)stop();return;}
    kind=kind==='original'?'original':'light';
    const chosen={...defaults[kind],...settings},key=kind+JSON.stringify(chosen);
    if(key!==signature){stop();mode=kind;options=chosen;signature=key;}
    resize();
    if(!active){active=true;frame=requestAnimationFrame(animate);}
  }
  document.addEventListener('visibilitychange',()=>{if(document.hidden&&active)stop();});
  reduced.addEventListener('change',()=>{if(reduced.matches&&active)stop();});
  // Read-only diagnostics used by regression checks and local performance testing.
  return {update,stop,stats:()=>({active,particles:particles.length,rockets:rockets.length,width,height})};
}
