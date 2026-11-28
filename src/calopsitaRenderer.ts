import { DaFeiYuRenderer, type DaFeiYuLayout } from './dafeiyuRenderer';

/**
 * Calopsita lutino (toda amarelinha) — companheira 2D desenhada por código.
 *
 * Herda do renderizador da 大肥鱼 toda a lógica de comportamento (digitar com as duas mãos,
 * mão no mouse, cauda batendo em tecla, tapar os olhos na senha, espiar da borda, rubor por
 * velocidade de digitação, olhar seguindo mouse/teclas) e troca só o desenho: corpo, topete,
 * bochechas laranja, olhos pretos, bico, cauda de penas e mãos fofinhas com almofadas rosa.
 *
 * Desenha no mesmo espaço de 224×278 px do sprite da baleia, então os pontos de ancoragem
 * herdados (olhos 0.390/0.598 × 0.476, ombros 0.39/0.61 × 0.653, cauda 0.56 × 0.785) batem.
 */

const C = {
  head: '#ffbf1f',
  headLight: '#ffd85a',
  body: '#ffc83a',
  bodyLight: '#ffdf78',
  belly: '#fff0b8',
  wing: '#ffd65a',
  wingBand: '#fff6d6',
  outline: '#a8700c',
  crest: '#ffb000',
  crestLight: '#ffd34d',
  cheek: '#ff7a1f',
  eye: '#120c0a',
  beak: '#f6c2b2',
  beakDark: '#c98c7e',
  mitten: '#fff1c9',
  mittenOutline: '#9a6a12',
  pad: '#ff9fb0',
  tail: '#f2ae18',
  tailTip: '#fff1c4',
} as const;

export class CalopsitaRenderer extends DaFeiYuRenderer {
  public releaseSprites(): void {
    // Sem sprites: tudo é desenhado por código.
  }

  public renderBody(ctx: CanvasRenderingContext2D, now: number, layout: DaFeiYuLayout, peekAmount = 0): void {
    const g = this.computeGeom(now, layout);
    const isHappy = !layout.privacyMode && layout.petEnergy > 0.25;
    const isBlinking = now < this.blinkUntil;
    const peekP = Math.max(0, Math.min(1, peekAmount));

    // Cauda atrás do corpo e do teclado (some ao espiar da borda).
    if (peekP <= 0.35) {
      const root = g.spritePointToWorld(0.56, 0.785);
      ctx.save();
      if (peekP > 0.05) ctx.globalAlpha *= Math.max(0, 1 - (peekP - 0.05) / 0.3);
      this.drawWhaleTail(ctx, root.x, root.y, root.x + this.tail.relX, root.y + this.tail.relY,
        this.tail.phase, this.tail.activeWag, layout.logicalW, 'back');
      ctx.restore();
    }

    let expr: 'idle' | 'blink' | 'shy' | 'happy' = 'idle';
    if (layout.privacyMode) expr = 'blink';
    else if (isHappy || this.moodTier === 2) expr = 'happy';
    else if (this.moodTier === 1) expr = 'shy';
    else if (isBlinking) expr = 'blink';

    ctx.save();
    if (peekP < 0.05) {
      ctx.beginPath();
      ctx.rect(0, 0, layout.logicalW, layout.kbCenterY - layout.kbHeight * 0.36);
      ctx.clip();
    }
    ctx.translate(g.charCenterX, g.pivotY);
    ctx.rotate(this.bodyTilt);
    ctx.scale(1 + this.bodyBob * 0.022, 1 - this.bodyBob * 0.018);
    ctx.translate(-g.drawW * 0.5, -g.drawH + g.pivotOff);
    ctx.scale(g.drawW / 224, g.drawH / 278);
    this.drawBird(ctx, now, expr, isHappy);
    ctx.restore();
  }

  /** Pássaro inteiro em coordenadas do sprite (224×278). */
  protected drawBird(ctx: CanvasRenderingContext2D, now: number, expr: 'idle' | 'blink' | 'shy' | 'happy', happy: boolean): void {
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';

    // Corpo
    const bodyGrad = ctx.createRadialGradient(100, 190, 10, 112, 225, 90);
    bodyGrad.addColorStop(0, C.bodyLight);
    bodyGrad.addColorStop(1, C.body);
    ctx.fillStyle = bodyGrad;
    ctx.strokeStyle = C.outline;
    ctx.lineWidth = 2.6;
    ctx.beginPath();
    ctx.ellipse(112, 226, 76, 68, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    // Asas dobradas nas laterais, com faixa clara
    for (const s of [-1, 1]) {
      ctx.save();
      ctx.translate(112 + s * 62, 222);
      ctx.rotate(s * -0.18);
      ctx.fillStyle = C.wing;
      ctx.strokeStyle = C.outline;
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.ellipse(0, 0, 20, 50, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = C.wingBand;
      ctx.beginPath();
      ctx.ellipse(s * 4, -8, 7, 24, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    // Barriga
    ctx.fillStyle = C.belly;
    ctx.beginPath();
    ctx.ellipse(112, 238, 50, 48, 0, 0, Math.PI * 2);
    ctx.fill();

    // Topete: 4 penas curvadas para trás, balançando com a respiração
    const sway = Math.sin(now * 0.0021) * 3 + (happy ? Math.sin(now * 0.012) * 4 : 0);
    const feathers = [
      { bx: 100, len: 0.62, w: 15, lean: -10 },
      { bx: 92, len: 0.86, w: 18, lean: -12 },
      { bx: 114, len: 0.82, w: 17, lean: 6 },
      { bx: 104, len: 1.0, w: 21, lean: -2 },
    ];
    for (const f of feathers) {
      const x0 = f.bx;
      const y0 = 78;
      // sobe e enrola para trás (para a direita), como o topete da calopsita
      const tipX = x0 + f.lean + 46 * f.len + sway;
      const tipY = y0 - 64 * f.len;
      const cx = x0 + f.lean - 6;
      const cy = y0 - 86 * f.len;
      this.featherShape(ctx, x0, y0, cx, cy, tipX, tipY, f.w, C.crest, C.crestLight);
    }

    // Cabeça
    const headGrad = ctx.createRadialGradient(96, 104, 8, 111, 130, 70);
    headGrad.addColorStop(0, C.headLight);
    headGrad.addColorStop(1, C.head);
    ctx.fillStyle = headGrad;
    ctx.strokeStyle = C.outline;
    ctx.lineWidth = 2.6;
    ctx.beginPath();
    ctx.ellipse(111, 130, 66, 62, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    // Bochechas laranja (a marca da calopsita)
    for (const cx of [64, 158]) {
      const grad = ctx.createRadialGradient(cx, 160, 2, cx, 160, 19);
      grad.addColorStop(0, C.cheek);
      grad.addColorStop(0.75, 'rgba(255, 122, 31, 0.85)');
      grad.addColorStop(1, 'rgba(255, 122, 31, 0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.ellipse(cx, 160, 19, 15, 0, 0, Math.PI * 2);
      ctx.fill();
    }

    // Rubor herdado (velocidade de digitação / carinho)
    if (this.blushLevel > 0.08) {
      for (const cx of [72, 150]) {
        ctx.fillStyle = `rgba(255, 96, 140, ${(this.blushLevel * 0.35).toFixed(3)})`;
        ctx.beginPath();
        ctx.ellipse(cx, 166, 11 + this.blushLevel * 4, 6 + this.blushLevel * 2, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Olhos pretos
    const eyes = [87.4, 134];
    if (expr === 'idle' || expr === 'shy') {
      const gx = this.eyeGazeX * 0.9;
      const gy = this.eyeGazeY * 0.8;
      for (const ex of eyes) {
        ctx.fillStyle = C.eye;
        ctx.beginPath();
        ctx.ellipse(ex + gx, 132 + gy, 10, 12.5, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#ffffff';
        ctx.beginPath();
        ctx.arc(ex + gx + 3.2, 127.5 + gy, 3.6, 0, Math.PI * 2);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(ex + gx - 3.0, 137 + gy, 1.6, 0, Math.PI * 2);
        ctx.fill();
      }
    } else {
      ctx.strokeStyle = C.eye;
      ctx.lineWidth = 3.4;
      for (const ex of eyes) {
        ctx.beginPath();
        if (expr === 'happy') ctx.arc(ex, 138, 9, Math.PI * 1.1, Math.PI * 1.9); // ^ ^
        else ctx.arc(ex, 128, 9, Math.PI * 0.15, Math.PI * 0.85); // fechadinho
        ctx.stroke();
      }
    }

    // Bico curvinho
    ctx.fillStyle = C.beak;
    ctx.strokeStyle = C.beakDark;
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    ctx.moveTo(100, 147);
    ctx.quadraticCurveTo(111, 141, 122, 147);
    ctx.quadraticCurveTo(120, 160, 111, 167);
    ctx.quadraticCurveTo(102, 160, 100, 147);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(103, 155);
    ctx.quadraticCurveTo(111, 159, 119, 155);
    ctx.stroke();
    ctx.fillStyle = C.beakDark;
    for (const nx of [106, 116]) {
      ctx.beginPath();
      ctx.arc(nx, 146.5, 1.1, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  /** Pena afinando de (x0,y0) até a ponta, com controle quadrático. */
  protected featherShape(ctx: CanvasRenderingContext2D, x0: number, y0: number, cx: number, cy: number,
    tx: number, ty: number, w: number, fill: string, light: string): void {
    const steps = 12;
    const left: Array<[number, number]> = [];
    const right: Array<[number, number]> = [];
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const o = 1 - t;
      const x = o * o * x0 + 2 * o * t * cx + t * t * tx;
      const y = o * o * y0 + 2 * o * t * cy + t * t * ty;
      const dx = 2 * o * (cx - x0) + 2 * t * (tx - cx);
      const dy = 2 * o * (cy - y0) + 2 * t * (ty - cy);
      const l = Math.max(0.001, Math.hypot(dx, dy));
      const r = w * 0.5 * (1 - t * 0.92);
      left.push([x - (dy / l) * r, y + (dx / l) * r]);
      right.push([x + (dy / l) * r, y - (dx / l) * r]);
    }
    const grad = ctx.createLinearGradient(x0, y0, tx, ty);
    grad.addColorStop(0, fill);
    grad.addColorStop(1, light);
    ctx.fillStyle = grad;
    ctx.strokeStyle = C.outline;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(left[0][0], left[0][1]);
    for (const p of left) ctx.lineTo(p[0], p[1]);
    for (let i = right.length - 1; i >= 0; i--) ctx.lineTo(right[i][0], right[i][1]);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  /** Cauda longa de penas no lugar da cauda de baleia (mesma trajetória da batida na tecla). */
  protected drawWhaleTail(ctx: CanvasRenderingContext2D, rootX: number, rootY: number, tipX: number, tipY: number,
    slapPhase: number, wagAngle: number, logicalW: number, layer: 'back' | 'front'): void {
    // Parada, a cauda da baleia fica escondida atrás do corpo; a de penas sai para o lado e balança.
    const rest = Math.max(0, 1 - slapPhase / 0.12);
    if (layer === 'back' && rest > 0) {
      const sway = Math.sin(performance.now() * 0.0018) * 6 + wagAngle * 30;
      tipX += (rootX + 128 - tipX) * rest;
      tipY += (rootY + 14 + sway - tipY) * rest;
    }
    const idleCtrlX = rootX + 52;
    const idleCtrlY = rootY - 6;
    const crossLeft = Math.max(0, Math.min(1, (rootX + 24 - tipX) / 145));
    const nearX = Math.min(logicalW - 18, Math.max(rootX + 94, tipX + 42));
    const nearY = Math.min(rootY - 42, (rootY + tipY) * 0.5 - 64);
    const farX = Math.min(logicalW - 16, rootX + 104);
    const farY = Math.max(rootY + 28, tipY - 14);
    const ctrlX = idleCtrlX + (nearX + (farX - nearX) * crossLeft - idleCtrlX) * slapPhase;
    const ctrlY = idleCtrlY + (nearY + (farY - nearY) * crossLeft - idleCtrlY) * slapPhase;

    // Na camada da frente só a metade final, por cima do teclado.
    const t0 = layer === 'front' ? 0.42 : 0;
    const at = (t: number) => {
      const o = 1 - t;
      return { x: o * o * rootX + 2 * o * t * ctrlX + t * t * tipX, y: o * o * rootY + 2 * o * t * ctrlY + t * t * tipY };
    };
    const a = at(t0);
    const m = at((t0 + 1) / 2);
    const sq = this.tail.squash;
    ctx.save();
    if (layer === 'front' && slapPhase > 0.25) {
      ctx.fillStyle = 'rgba(120, 80, 10, 0.18)';
      ctx.beginPath();
      ctx.ellipse(tipX, tipY + 6, 20, 11, 0, 0, Math.PI * 2);
      ctx.fill();
    }
    // três penas: duas laterais mais curtas e a central longa
    const ang = Math.atan2(tipY - m.y, tipX - m.x) + wagAngle;
    for (const k of [-1, 1, 0]) {
      const spread = k * (7 + sq * 4);
      const nx = -Math.sin(ang) * spread;
      const ny = Math.cos(ang) * spread;
      const shrink = k === 0 ? 1 : 0.86;
      const ex = a.x + (tipX - a.x) * shrink + nx;
      const ey = a.y + (tipY - a.y) * shrink + ny;
      this.featherShape(ctx, a.x, a.y, m.x + nx * 0.5, m.y + ny * 0.5, ex, ey, layer === 'front' ? 28 : 34,
        C.tail, C.tailTip);
    }
    ctx.restore();
  }

  /** Bracinho amarelo de penas + luvinha creme com almofada rosa. */
  protected drawChubbyArm(ctx: CanvasRenderingContext2D, sx: number, sy: number, targetX: number, targetY: number,
    side: 'left' | 'right', squash: number, maxLen: number): void {
    const dx = targetX - sx;
    const dy = targetY - sy;
    const rawLen = Math.max(1, Math.hypot(dx, dy));
    const len = Math.min(rawLen, maxLen);
    const ux = dx / rawLen;
    const uy = dy / rawLen;
    const px = sx + ux * len;
    const py = sy + uy * len;
    const nx = -uy;
    const ny = ux;
    const ang = Math.atan2(dy, dx);
    const sgn = side === 'left' ? -1 : 1;
    const wristDist = Math.max(14, len - 9);
    const wx = sx + ux * wristDist;
    const wy = sy + uy * wristDist;
    const rSh = 10;
    const rCuff = 11;
    const midX = (sx + wx) * 0.5 + nx * (sgn * 2.5);
    const midY = (sy + wy) * 0.5 + ny * (sgn * 2.5);

    ctx.save();
    const grad = ctx.createLinearGradient(sx, sy, wx, wy);
    grad.addColorStop(0, C.body);
    grad.addColorStop(1, C.wing);
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.moveTo(sx + nx * rSh, sy + ny * rSh);
    ctx.quadraticCurveTo(midX + nx * 11, midY + ny * 11, wx + nx * rCuff, wy + ny * rCuff);
    ctx.lineTo(wx - nx * rCuff, wy - ny * rCuff);
    ctx.quadraticCurveTo(midX - nx * 11, midY - ny * 11, sx - nx * rSh, sy - ny * rSh);
    ctx.closePath();
    ctx.fill();
    ctx.beginPath();
    ctx.arc(sx, sy, rSh, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = C.outline;
    ctx.lineWidth = 2.2;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(sx + nx * rSh, sy + ny * rSh);
    ctx.quadraticCurveTo(midX + nx * 11, midY + ny * 11, wx + nx * rCuff, wy + ny * rCuff);
    ctx.moveTo(sx - nx * rSh, sy - ny * rSh);
    ctx.quadraticCurveTo(midX - nx * 11, midY - ny * 11, wx - nx * rCuff, wy - ny * rCuff);
    ctx.stroke();

    // punho de peninhas claras
    ctx.save();
    ctx.translate(wx, wy);
    ctx.rotate(ang + Math.PI / 2);
    ctx.fillStyle = C.wingBand;
    ctx.strokeStyle = C.outline;
    ctx.lineWidth = 1.4;
    for (let i = -2; i <= 2; i++) {
      ctx.beginPath();
      ctx.ellipse(i * 4.2, 0, 3.6, 5.2, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    ctx.restore();

    this.drawMitten(ctx, px, py, ang, squash);
    ctx.restore();
  }

  /** Luvinha fofa: palma, três dedinhos e almofadas cor-de-rosa voltadas para o teclado. */
  protected drawMitten(ctx: CanvasRenderingContext2D, x: number, y: number, ang: number, squash: number): void {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(ang);
    ctx.scale(1 + squash * 0.14, 1 - squash * 0.1);
    ctx.fillStyle = C.mitten;
    ctx.strokeStyle = C.mittenOutline;
    ctx.lineWidth = 1.9;
    for (const oy of [-5.2, 0, 5.2]) {
      ctx.beginPath();
      ctx.arc(6.6, oy, 3.8, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.ellipse(0, 0, 9, 8.6, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = C.pad;
    ctx.beginPath();
    ctx.ellipse(0.8, 0, 3.6, 4.2, 0, 0, Math.PI * 2);
    ctx.fill();
    for (const oy of [-5.2, 0, 5.2]) {
      ctx.beginPath();
      ctx.arc(6.8, oy, 1.4, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = 'rgba(255,255,255,0.75)';
    ctx.beginPath();
    ctx.arc(-3, -3.4, 1.9, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  public renderForeground(ctx: CanvasRenderingContext2D, dt: number, now: number, layout: DaFeiYuLayout): void {
    // A base desenha ondinhas d'água e 💙💧; aqui trocamos por pluminhas amarelas e 💛.
    const ripples = this.ripples.splice(0);
    const particles = this.particles.splice(0);
    super.renderForeground(ctx, dt, now, layout);
    this.ripples.push(...ripples);
    this.particles.push(...particles);

    for (const rp of this.ripples) {
      ctx.save();
      ctx.globalAlpha = rp.life * 0.8;
      ctx.strokeStyle = '#ffc83a';
      ctx.lineWidth = 2.2;
      ctx.setLineDash([3, 4]);
      ctx.beginPath();
      ctx.ellipse(rp.x, rp.y, rp.r, rp.r * 0.55, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
    for (const p of this.particles) {
      ctx.save();
      ctx.globalAlpha = Math.max(0, p.life);
      ctx.font = '14px sans-serif';
      ctx.fillText(p.kind === 'heart' ? '💛' : '🪶', p.x, p.y);
      ctx.restore();
    }
  }

  public renderEdgePeekHands(ctx: CanvasRenderingContext2D, edgeX: number, midY: number, isLeft: boolean,
    peekP: number, now: number): void {
    const alpha = Math.max(0, Math.min(1, (peekP - 0.22) / 0.38));
    if (alpha <= 0.001) return;
    const dir = isLeft ? 1 : -1;
    const slide = (1 - Math.min(1, peekP)) * 24;
    ctx.save();
    ctx.globalAlpha *= alpha;
    for (const side of [-1, 1] as const) {
      const bob = Math.sin(now * 0.0032 + (side < 0 ? 0 : Math.PI)) * 1.4;
      const py = midY + side * 72 + bob;
      ctx.save();
      ctx.translate(edgeX - dir * slide, py);
      ctx.scale(dir, 1);
      ctx.fillStyle = C.body;
      ctx.strokeStyle = C.outline;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(-18, -9.5);
      ctx.quadraticCurveTo(-4, -10.5, 5, -11);
      ctx.lineTo(5, 11);
      ctx.quadraticCurveTo(-4, 10.5, -18, 9.5);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      this.drawMitten(ctx, 13, 0, 0, 0);
      ctx.restore();
    }
    ctx.restore();
  }
}
