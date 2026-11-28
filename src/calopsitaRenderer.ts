import { DaFeiYuRenderer, type DaFeiYuLayout } from './dafeiyuRenderer';
import paradaUrl from './assets/calopsita/parada.png';
import digitandoUrl from './assets/calopsita/digitando.png';
import caudaUrl from './assets/calopsita/cauda.png';
import bravaUrl from './assets/calopsita/brava.png';
import senhaUrl from './assets/calopsita/senha.png';
import curiosaUrl from './assets/calopsita/curiosa.png';

/**
 * Calopsita lutino de pelúcia (headset, coleira azul com sino) — companheira 2D por sprites.
 *
 * Os seis sprites vêm da folha de referência do Antigravity (arte/calopsita/referencia),
 * recortados com a mesma caixa por `arte/calopsita/recortar_sprites.py`, então ficam alinhados
 * entre si. O comportamento (teclas, mouse, cauda, senha, espiar, rubor) é herdado do
 * renderizador da 大肥鱼; aqui só escolhemos o sprite do estado e desenhamos por código o que
 * precisa seguir a tela em tempo real: cauda batendo na tecla, asa no mouse e piscadas.
 *
 * Espaço do sprite: 500×580 px; o topo do teclado da referência fica em y=550.
 */

type Pose = 'parada' | 'digitando' | 'cauda' | 'brava' | 'senha' | 'curiosa';

const URLS: Record<Pose, string> = {
  parada: paradaUrl,
  digitando: digitandoUrl,
  cauda: caudaUrl,
  brava: bravaUrl,
  senha: senhaUrl,
  curiosa: curiosaUrl,
};

const SPRITE_W = 500;
const SPRITE_H = 580;
const SPRITE_KB_Y = 550; // linha do teclado no sprite
const SPRITE_CX = 250;
const SCALE = 0.54; // px lógicos por px do sprite (teclado da referência ≈ teclado 65% do app)
// Olhos do sprite "parada" (apagados no PNG; desenhados aqui para seguir o mouse).
const EYES = [
  { x: 190, y: 335, rx: 22, ry: 26 },
  { x: 291, y: 334, rx: 21, ry: 26 },
];
/** px do sprite por unidade de olhar herdada (que está no espaço 224 px da baleia). */
const GAZE_GAIN = 2.0;

const FUR = '#eecc80';
const FUR_LIGHT = '#f8e2a6';
const FUR_DARK = '#d9aa55';

export class CalopsitaRenderer extends DaFeiYuRenderer {
  private imgs: Record<Pose, HTMLImageElement> | null = null;
  private pose: Pose = 'parada';
  private prevPose: Pose = 'parada';
  private poseAt = 0;
  private nextCuriousAt = performance.now() + 9000 + Math.random() * 6000;
  private curiousUntil = 0;
  private mouseWing = { x: 0, y: 0, init: false };

  private ensureImgs(): Record<Pose, HTMLImageElement> {
    if (!this.imgs) {
      const out = {} as Record<Pose, HTMLImageElement>;
      for (const k of Object.keys(URLS) as Pose[]) {
        const img = new Image();
        img.decoding = 'async';
        img.src = URLS[k];
        out[k] = img;
      }
      this.imgs = out;
    }
    return this.imgs;
  }

  public releaseSprites(): void {
    if (this.imgs) {
      for (const img of Object.values(this.imgs)) img.src = '';
      this.imgs = null;
    }
  }

  // ---------- geometria ----------
  /** Transformação sprite → mundo (lógico), incluindo respiração, deslocamento e inclinação. */
  private frame(now: number, layout: DaFeiYuLayout) {
    const g = this.computeGeom(now, layout);
    const breath = g.charBaseY - (layout.is108 ? 366 : 364);
    const lineY = layout.kbCenterY - layout.kbHeight * 0.36;
    const baseX = g.charCenterX;
    const baseY = lineY + 6 + breath;
    const tilt = this.bodyTilt;
    const toWorld = (sx: number, sy: number) => {
      const lx = (sx - SPRITE_CX) * SCALE;
      const ly = (sy - SPRITE_KB_Y) * SCALE;
      const c = Math.cos(tilt);
      const s = Math.sin(tilt);
      return { x: baseX + lx * c - ly * s, y: baseY + lx * s + ly * c };
    };
    // a mecânica herdada guarda a ponta da cauda relativa à raiz da baleia
    const baseTail = g.spritePointToWorld(0.56, 0.785);
    const tailTip = { x: baseTail.x + this.tail.relX, y: baseTail.y + this.tail.relY };
    return { baseX, baseY, lineY, tilt, toWorld, tailTip };
  }

  private choosePose(now: number, layout: DaFeiYuLayout): Pose {
    if (layout.privacyMode) return 'senha';
    const tailBusy = this.tail.phase > 0.12 || this.tail.heldVks.size > 0;
    const handsBusy = this.leftHand.heldVks.size > 0 || this.rightHand.heldVks.size > 0;
    const typing = now - this.lastKeyAt < 550 || handsBusy;
    if (tailBusy) return 'cauda';
    if (typing && this.moodTier === 2) return 'brava'; // digitando muito rápido = batendo com força
    if (typing) return 'digitando';
    const mouseMode = layout.mouseLeft || layout.mouseRight || now - layout.mouseActiveAt < 900;
    if (mouseMode) return 'parada';
    // de vez em quando, parada, fica curiosa olhando para o lado
    if (now > this.nextCuriousAt) {
      this.curiousUntil = now + 2600;
      this.nextCuriousAt = now + 12000 + Math.random() * 9000;
    }
    if (now < this.curiousUntil && layout.petEnergy <= 0.25) return 'curiosa';
    return 'parada';
  }

  // ---------- camada 1: corpo ----------
  public renderBody(ctx: CanvasRenderingContext2D, now: number, layout: DaFeiYuLayout, peekAmount = 0): void {
    const f = this.frame(now, layout);
    const peekP = Math.max(0, Math.min(1, peekAmount));
    const imgs = this.ensureImgs();

    const want = this.choosePose(now, layout);
    if (want !== this.pose) {
      this.prevPose = this.pose;
      this.pose = want;
      this.poseAt = now;
    }

    // cauda atrás do corpo (some ao espiar da borda)
    if (peekP <= 0.35) {
      const root = f.toWorld(410, 520);
      ctx.save();
      if (peekP > 0.05) ctx.globalAlpha *= Math.max(0, 1 - (peekP - 0.05) / 0.3);
      this.drawWhaleTail(ctx, root.x, root.y, f.tailTip.x, f.tailTip.y,
        this.tail.phase, this.tail.activeWag, layout.logicalW, 'back');
      ctx.restore();
    }

    ctx.save();
    if (peekP < 0.05) {
      ctx.beginPath();
      ctx.rect(0, 0, layout.logicalW, f.lineY + 2);
      ctx.clip();
    }
    ctx.translate(f.baseX, f.baseY);
    ctx.rotate(f.tilt);
    const happy = !layout.privacyMode && layout.petEnergy > 0.25;
    const hop = happy ? Math.abs(Math.sin(now * 0.012)) * 0.035 : 0;
    ctx.scale(1 + this.bodyBob * 0.022 + hop * 0.4, 1 - this.bodyBob * 0.018 + hop);
    ctx.translate(-SPRITE_CX * SCALE, -SPRITE_KB_Y * SCALE);
    ctx.scale(SCALE, SCALE);

    const fade = Math.min(1, (now - this.poseAt) / 110);
    const prev = imgs[this.prevPose];
    const cur = imgs[this.pose];
    if (fade < 1 && prev.complete && prev.naturalWidth > 0) {
      ctx.globalAlpha = 1 - fade;
      ctx.drawImage(prev, 0, 0, SPRITE_W, SPRITE_H);
    }
    if (cur.complete && cur.naturalWidth > 0) {
      ctx.globalAlpha = fade;
      ctx.drawImage(cur, 0, 0, SPRITE_W, SPRITE_H);
    }
    ctx.globalAlpha = 1;

    // olhos do sprite "parada": abertos seguindo o mouse, ou fechados (piscar / feliz)
    if (this.pose === 'parada') {
      const blinking = now < this.blinkUntil;
      ctx.globalAlpha = fade;
      if (blinking || happy) this.drawClosedEyes(ctx, happy);
      else this.drawOpenEyes(ctx);
      ctx.globalAlpha = 1;
    }

    // rubor herdado (digitação rápida / carinho): reforça as bochechas
    if (this.blushLevel > 0.08 && this.pose !== 'senha') {
      for (const ch of [{ x: 150, y: 392 }, { x: 335, y: 392 }]) {
        const r = 34 + this.blushLevel * 10;
        const grad = ctx.createRadialGradient(ch.x, ch.y, 2, ch.x, ch.y, r);
        grad.addColorStop(0, `rgba(255, 70, 90, ${(this.blushLevel * 0.35).toFixed(3)})`);
        grad.addColorStop(1, 'rgba(255, 70, 90, 0)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.ellipse(ch.x, ch.y, r, r * 0.8, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.restore();
  }

  /** Olhos de botão pretos e brilhantes; o botão desliza para o cursor e o brilho acompanha menos. */
  private drawOpenEyes(ctx: CanvasRenderingContext2D): void {
    const gx = Math.max(-9, Math.min(9, this.eyeGazeX * GAZE_GAIN));
    const gy = Math.max(-7, Math.min(7, this.eyeGazeY * GAZE_GAIN));
    for (const e of EYES) {
      // cavidade suave (disfarça o pelo reconstruído atrás do olho)
      const sock = ctx.createRadialGradient(e.x, e.y, e.rx * 0.6, e.x, e.y, e.rx + 9);
      sock.addColorStop(0, 'rgba(150, 105, 40, 0.30)');
      sock.addColorStop(1, 'rgba(150, 105, 40, 0)');
      ctx.fillStyle = sock;
      ctx.beginPath();
      ctx.ellipse(e.x, e.y + 1, e.rx + 9, e.ry + 9, 0, 0, Math.PI * 2);
      ctx.fill();

      const cx = e.x + gx;
      const cy = e.y + gy;
      const body = ctx.createRadialGradient(cx - e.rx * 0.3, cy - e.ry * 0.35, 2, cx, cy, e.ry * 1.05);
      body.addColorStop(0, '#3a3634');
      body.addColorStop(0.55, '#141110');
      body.addColorStop(1, '#050404');
      ctx.fillStyle = body;
      ctx.beginPath();
      ctx.ellipse(cx, cy, e.rx, e.ry, 0, 0, Math.PI * 2);
      ctx.fill();

      // brilho principal (canto superior direito, como na arte) + reflexo pequeno
      const hx = cx + 6 + gx * 0.35;
      const hy = cy - 10 + gy * 0.35;
      ctx.fillStyle = '#ffffff';
      ctx.beginPath();
      ctx.ellipse(hx, hy, 6.5, 7, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(255, 255, 255, 0.55)';
      ctx.beginPath();
      ctx.arc(cx - 7 + gx * 0.2, cy + 11 + gy * 0.2, 2.6, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  /** Pálpebras de pelúcia por cima dos olhos de botão: arco para baixo (piscar) ou ^ ^ (feliz). */
  private drawClosedEyes(ctx: CanvasRenderingContext2D, happy: boolean): void {
    for (const e of EYES) {
      const grad = ctx.createRadialGradient(e.x - 6, e.y - 8, 2, e.x, e.y, 32);
      grad.addColorStop(0, FUR_LIGHT);
      grad.addColorStop(1, FUR);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.ellipse(e.x, e.y, e.rx + 6, e.ry + 6, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#1b120c';
      ctx.lineWidth = 6;
      ctx.lineCap = 'round';
      ctx.beginPath();
      if (happy) ctx.arc(e.x, e.y + 10, 16, Math.PI * 1.15, Math.PI * 1.85);
      else ctx.arc(e.x, e.y - 6, 16, Math.PI * 0.18, Math.PI * 0.82);
      ctx.stroke();
    }
  }

  // ---------- cauda ----------
  /** Cauda de penas felpudas no lugar da cauda de baleia (mesma trajetória da batida na tecla). */
  protected drawWhaleTail(ctx: CanvasRenderingContext2D, rootX: number, rootY: number, tipX: number, tipY: number,
    slapPhase: number, wagAngle: number, logicalW: number, layer: 'back' | 'front'): void {
    const rest = Math.max(0, 1 - slapPhase / 0.12);
    if (layer === 'back' && rest > 0) {
      // parada: a cauda descansa para a direita, balançando de leve
      const sway = Math.sin(performance.now() * 0.0018) * 5 + wagAngle * 30;
      tipX += (rootX + 70 - tipX) * rest;
      tipY += (rootY + 10 + sway - tipY) * rest;
    }
    const idleCtrlX = rootX + 40;
    const idleCtrlY = rootY - 4;
    const crossLeft = Math.max(0, Math.min(1, (rootX + 24 - tipX) / 145));
    const nearX = Math.min(logicalW - 18, Math.max(rootX + 94, tipX + 42));
    const nearY = Math.min(rootY - 42, (rootY + tipY) * 0.5 - 64);
    const farX = Math.min(logicalW - 16, rootX + 104);
    const farY = Math.max(rootY + 28, tipY - 14);
    const ctrlX = idleCtrlX + (nearX + (farX - nearX) * crossLeft - idleCtrlX) * slapPhase;
    const ctrlY = idleCtrlY + (nearY + (farY - nearY) * crossLeft - idleCtrlY) * slapPhase;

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
      ctx.fillStyle = 'rgba(120, 80, 10, 0.16)';
      ctx.beginPath();
      ctx.ellipse(tipX, tipY + 6, 18, 9, 0, 0, Math.PI * 2);
      ctx.fill();
    }
    const ang = Math.atan2(tipY - m.y, tipX - m.x) + wagAngle;
    for (const k of [-1, 1, 0]) {
      const spread = k * (11 + sq * 5);
      const nx = -Math.sin(ang) * spread;
      const ny = Math.cos(ang) * spread;
      const shrink = k === 0 ? 1 : 0.84;
      this.fluffyFeather(ctx, a.x, a.y, m.x + nx * 0.5, m.y + ny * 0.5,
        a.x + (tipX - a.x) * shrink + nx, a.y + (tipY - a.y) * shrink + ny, layer === 'front' ? 30 : 34);
    }
    ctx.restore();
  }

  /** Pena macia: corpo afinando, sem contorno duro, com brilho central (combina com a pelúcia). */
  private fluffyFeather(ctx: CanvasRenderingContext2D, x0: number, y0: number, cx: number, cy: number,
    tx: number, ty: number, w: number): void {
    const steps = 14;
    const left: Array<[number, number]> = [];
    const right: Array<[number, number]> = [];
    const mid: Array<[number, number]> = [];
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const o = 1 - t;
      const x = o * o * x0 + 2 * o * t * cx + t * t * tx;
      const y = o * o * y0 + 2 * o * t * cy + t * t * ty;
      const dx = 2 * o * (cx - x0) + 2 * t * (tx - cx);
      const dy = 2 * o * (cy - y0) + 2 * t * (ty - cy);
      const l = Math.max(0.001, Math.hypot(dx, dy));
      const r = w * 0.5 * Math.sin(Math.PI * (0.18 + t * 0.82)) * (1 - t * 0.35);
      left.push([x - (dy / l) * r, y + (dx / l) * r]);
      right.push([x + (dy / l) * r, y - (dx / l) * r]);
      mid.push([x, y]);
    }
    ctx.shadowColor = 'rgba(140, 90, 20, 0.25)';
    ctx.shadowBlur = 3;
    const grad = ctx.createLinearGradient(x0, y0, tx, ty);
    grad.addColorStop(0, FUR_DARK);
    grad.addColorStop(0.5, FUR);
    grad.addColorStop(1, FUR_LIGHT);
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.moveTo(left[0][0], left[0][1]);
    for (const p of left) ctx.lineTo(p[0], p[1]);
    for (let i = right.length - 1; i >= 0; i--) ctx.lineTo(right[i][0], right[i][1]);
    ctx.closePath();
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.strokeStyle = 'rgba(255, 245, 210, 0.55)';
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    mid.slice(1, -2).forEach((p, i) => (i === 0 ? ctx.moveTo(p[0], p[1]) : ctx.lineTo(p[0], p[1])));
    ctx.stroke();
  }

  // ---------- camada 2: por cima do teclado ----------
  public renderForeground(ctx: CanvasRenderingContext2D, dt: number, now: number, layout: DaFeiYuLayout): void {
    const f = this.frame(now, layout);

    for (const rp of this.ripples) {
      ctx.save();
      ctx.globalAlpha = rp.life * 0.8;
      ctx.strokeStyle = FUR_DARK;
      ctx.lineWidth = 2;
      ctx.setLineDash([3, 4]);
      ctx.beginPath();
      ctx.ellipse(rp.x, rp.y, rp.r, rp.r * 0.55, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    // cauda: metade da frente, só enquanto bate na tecla
    if (this.tail.phase > 0.12) {
      const root = f.toWorld(410, 520);
      this.drawWhaleTail(ctx, root.x, root.y, f.tailTip.x, f.tailTip.y,
        this.tail.phase, this.tail.activeWag, layout.logicalW, 'front');
    }

    // asa esquerda no mouse (os outros estados já têm as asas desenhadas no sprite)
    const mouseMode = !layout.privacyMode && this.pose === 'parada' &&
      (layout.mouseLeft || layout.mouseRight || now - layout.mouseActiveAt < 900);
    const sh = f.toWorld(118, 470);
    if (!this.mouseWing.init) {
      this.mouseWing = { x: sh.x, y: sh.y + 20, init: true };
    }
    const press = layout.mouseLeft || layout.mouseRight ? 2.5 : 0;
    const tx = mouseMode ? layout.mouseBtnX : sh.x + 4;
    const ty = mouseMode ? layout.mouseBtnY + press : sh.y + 24;
    const k = 1 - Math.exp(-22 * dt);
    this.mouseWing.x += (tx - this.mouseWing.x) * k;
    this.mouseWing.y += (ty - this.mouseWing.y) * k;
    if (mouseMode || Math.hypot(this.mouseWing.x - (sh.x + 4), this.mouseWing.y - (sh.y + 24)) > 3) {
      this.drawWing(ctx, sh.x, sh.y, this.mouseWing.x, this.mouseWing.y);
    }

    for (const p of this.particles) {
      ctx.save();
      ctx.globalAlpha = Math.max(0, p.life);
      ctx.font = '14px sans-serif';
      ctx.fillText(p.kind === 'heart' ? '💛' : '🪶', p.x, p.y);
      ctx.restore();
    }
  }

  /** Asinha felpuda saindo do ombro até o ponto (mouse), com pontinhas de pena. */
  private drawWing(ctx: CanvasRenderingContext2D, sx: number, sy: number, x: number, y: number): void {
    const dx = x - sx;
    const dy = y - sy;
    const len = Math.min(Math.hypot(dx, dy), 92);
    const ang = Math.atan2(dy, dx);
    ctx.save();
    ctx.translate(sx, sy);
    ctx.rotate(ang);
    ctx.shadowColor = 'rgba(140, 90, 20, 0.28)';
    ctx.shadowBlur = 4;
    const grad = ctx.createLinearGradient(0, -12, 0, 12);
    grad.addColorStop(0, FUR_LIGHT);
    grad.addColorStop(1, FUR_DARK);
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.moveTo(0, -13);
    ctx.quadraticCurveTo(len * 0.55, -15, len, -7);
    // pontinhas de pena na ponta
    for (let i = 0; i < 4; i++) {
      const yy = -7 + i * 4.6;
      ctx.quadraticCurveTo(len + 9, yy + 1.2, len, yy + 2.3);
    }
    ctx.quadraticCurveTo(len * 0.55, 15, 0, 13);
    ctx.closePath();
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.strokeStyle = 'rgba(255, 245, 210, 0.5)';
    ctx.lineWidth = 1.3;
    ctx.beginPath();
    ctx.moveTo(6, -2);
    ctx.quadraticCurveTo(len * 0.5, -4, len - 4, -1);
    ctx.stroke();
    ctx.restore();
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
      const ax = edgeX - dir * slide;
      this.drawWing(ctx, ax - dir * 18, py, ax + dir * 16, py);
    }
    ctx.restore();
  }
}
