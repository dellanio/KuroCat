// Bancada visual: seis motores reais (KuroCatEngine 2D) com a calopsita, cada um num estado.
// npx vite  →  http://localhost:1420/dev/calopsita.html
import { KuroCatEngine } from '../src/catEngine';

type Scene = { title: string; run: (e: KuroCatEngine, t: number) => void; setup?: (e: KuroCatEngine) => void };

const VK_A = 0x41, VK_L = 0x4c, VK_SPACE = 0x20;
const pulse = (e: KuroCatEngine, vk: number, t: number, period: number) => {
  if (t % period < 16) {
    e.onKeyDown(vk, false);
    setTimeout(() => e.onKeyUp(vk), 90);
  }
};

const scenes: Scene[] = [
  { title: 'parada (olhando)', run: () => {} },
  { title: 'digitando com as duas mãos', run: (e, t) => { pulse(e, VK_A, t, 240); pulse(e, VK_L, t + 120, 240); } },
  { title: 'cauda na tecla (espaço)', run: (e, t) => pulse(e, VK_SPACE, t, 400) },
  { title: 'mão no mouse', run: (e, t) => { if (t % 300 < 16) { e.onMouseDown('left'); setTimeout(() => e.onMouseUp('left'), 120); } } },
  { title: 'senha: tapa os olhos', setup: (e) => e.setPrivacyMode(true), run: () => {} },
  { title: 'carinho: feliz', setup: (e) => e.triggerHappyDemo(600000), run: () => {} },
];

const grid = document.getElementById('grid')!;
const engines: Array<{ e: KuroCatEngine; s: Scene }> = [];
for (const s of scenes) {
  const fig = document.createElement('figure');
  const c = document.createElement('canvas');
  const cap = document.createElement('figcaption');
  cap.textContent = s.title;
  fig.append(c, cap);
  grid.append(fig);
  const e = new KuroCatEngine(c, { embedded: true });
  e.setCatAppearance('calopsita');
  e.start();
  e.resize();
  s.setup?.(e);
  engines.push({ e, s });
}
const t0 = performance.now();
setInterval(() => {
  const t = performance.now() - t0;
  for (const { e, s } of engines) s.run(e, t);
}, 16);
