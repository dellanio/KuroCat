"""Recorta os 6 estados da folha do Antigravity, remove o fundo (rembg) e gera sprites PNG.

uso: <python com rembg> recortar_sprites.py <folha.jpg> <pasta_saida>
Cada célula tem 800x896; o teclado começa em y≈610 em todas. A caixa é a mesma para
todas as células, então os sprites ficam alinhados entre si (o app troca entre eles).
"""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter
from rembg import new_session, remove

SHEET = Path(sys.argv[1])
OUT = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)

CELL_W, CELL_H = 800, 896
BOX = (150, 60, 650, 640)  # x0, y0, x1, y1 dentro da célula (inclui 30 px do teclado; o app recorta)
STATES = {
    "parada": (0, 0),
    "digitando": (0, 1),
    "cauda": (0, 2),
    "brava": (1, 0),
    "senha": (1, 1),
    "curiosa": (1, 2),
}



def limpar_baloes(a: np.ndarray, reg: tuple[int, int, int, int], session) -> np.ndarray:
    """Remove os balõezinhos de letras desenhados na referência (o app desenha os próprios).

    Sobre o fundo, apaga; sobre o pássaro, reconstrói o pelo com inpaint.
    reg = (y0, y1, x0, x1) no espaço do sprite.
    """
    rgb = a[..., :3].astype(np.float32)
    mx, mn = rgb.max(-1), rgb.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1)
    area = np.zeros(a.shape[:2], bool)
    area[reg[0]:reg[1], reg[2]:reg[3]] = True
    # só o branco dos balões; as letras escuras entram fechando os buracos por dentro
    m = (((sat < 0.16) & (mx > 170)) & (a[..., 3] > 40) & area).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    m = np.zeros_like(m)
    cv2.drawContours(m, [c for c in cnts if cv2.contourArea(c) > 150], -1, 255, thickness=-1)
    m = cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=2)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    keep = np.zeros_like(m)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] > 150:
            keep[lab == i] = 255
    bgr = cv2.cvtColor(np.ascontiguousarray(a[..., :3]), cv2.COLOR_RGB2BGR)
    out = a.copy()
    out[..., :3] = cv2.cvtColor(cv2.inpaint(bgr, keep, 9, cv2.INPAINT_TELEA), cv2.COLOR_BGR2RGB)
    # transparência da área limpa: a IA de recorte decide de novo sobre a imagem reconstruída
    flat = Image.fromarray(out[..., :3]).convert("RGB")
    redo = np.asarray(remove(flat, session=session, post_process_mask=True))[..., 3]
    out[..., 3] = np.where(keep > 0, redo, a[..., 3]).astype(np.uint8)
    return out


def tapar_buracos(a: np.ndarray, max_area: int = 400) -> np.ndarray:
    """Buracos pequenos de transparência dentro do corpo (ex.: brilho branco do olho que a IA
    tratou como fundo) voltam a ser opacos."""
    transp = (a[..., 3] < 128).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(transp, connectivity=4)
    h, w = transp.shape
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        toca_borda = x == 0 or y == 0 or x + bw >= w or y + bh >= h
        if not toca_borda and area <= max_area:
            a[lab == i, 3] = 255
    return a


# Olhos do sprite "parada" (centro, raios): o app desenha olhos que seguem o mouse por cima.
OLHOS_PARADA = [(190, 335, 22, 26), (291, 334, 21, 26)]


def apagar_olhos(a: np.ndarray) -> np.ndarray:
    m = np.zeros(a.shape[:2], np.uint8)
    for cx, cy, rx, ry in OLHOS_PARADA:
        cv2.ellipse(m, (cx, cy), (rx + 10, ry + 9), 0, 0, 360, 255, -1)
    bgr = cv2.cvtColor(np.ascontiguousarray(a[..., :3]), cv2.COLOR_RGB2BGR)
    a[..., :3] = cv2.cvtColor(cv2.inpaint(bgr, m, 12, cv2.INPAINT_TELEA), cv2.COLOR_BGR2RGB)
    return a


sheet = Image.open(SHEET).convert("RGB")
session = new_session("isnet-general-use")
for name, (r, c) in STATES.items():
    ox, oy = c * CELL_W, r * CELL_H
    cell = sheet.crop((ox, oy, ox + CELL_W, oy + CELL_H))
    cut = remove(cell, session=session, post_process_mask=True)
    # O fundo é cinza/branco neutro; penas amarelas/laranja saturadas que a IA perdeu
    # (topete claro sobre xadrez claro) voltam pela máscara de cor.
    hsv = np.asarray(cell.convert("HSV"), dtype=np.float32)
    h, sat, val = hsv[..., 0] * 360 / 255, hsv[..., 1] / 255, hsv[..., 2] / 255
    yellow = ((h > 18) & (h < 62) & (sat > 0.20) & (val > 0.45)).astype(np.uint8) * 255
    ymask = Image.fromarray(yellow).filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(1.2))
    a = np.maximum(np.asarray(cut)[..., 3], np.asarray(ymask))
    rgba = np.dstack([np.asarray(cell), a]).astype(np.uint8)
    sprite_arr = rgba[BOX[1]:BOX[3], BOX[0]:BOX[2]].copy()
    # resto do mini mouse no canto inferior esquerdo
    sprite_arr[470:, :48, 3] = 0
    if name == "digitando":
        sprite_arr = limpar_baloes(sprite_arr, (400, 545, 250, 500), session)
        # os balões cobriam o sino: enxerta peito+coleira+sino do sprite "parada"
        # (coleira: parada cx=251 cy=465; digitando cx=258 cy=475)
        doador = np.asarray(Image.open(OUT / "parada.png").convert("RGBA")).astype(np.float32)
        dx, dy = 7, 10
        y0, y1, x0, x1 = 448, 540, 200, 330
        patch = doador[y0:y1, x0:x1]
        yy, xx = np.mgrid[y0:y1, x0:x1]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        d = ((xx - cx) / ((x1 - x0) / 2)) ** 2 + ((yy - cy) / ((y1 - y0) / 2)) ** 2
        w = (np.clip((1 - d) / 0.35, 0, 1) * (patch[..., 3] / 255))[..., None]
        alvo = sprite_arr[y0 + dy:y1 + dy, x0 + dx:x1 + dx].astype(np.float32)
        alvo[..., :3] = alvo[..., :3] * (1 - w) + patch[..., :3] * w
        alvo[..., 3] = np.maximum(alvo[..., 3], patch[..., 3] * w[..., 0])
        sprite_arr[y0 + dy:y1 + dy, x0 + dx:x1 + dx] = alvo.astype(np.uint8)
        # restos acinzentados (borrão e haste do balão) sobre a asa direita: pelo por inpaint
        ry0, ry1, rx0, rx1 = 480, 580, 300, 420
        sub = sprite_arr[ry0:ry1, rx0:rx1]
        rgb = sub[..., :3].astype(np.float32)
        mx, mn = rgb.max(-1), rgb.min(-1)
        cinza = ((mx - mn) / np.maximum(mx, 1) < 0.24) & (sub[..., 3] > 40)
        cinza = cv2.dilate(cinza.astype(np.uint8) * 255, np.ones((3, 3), np.uint8), iterations=2)
        bgr = cv2.cvtColor(np.ascontiguousarray(sub[..., :3]), cv2.COLOR_RGB2BGR)
        sub[..., :3] = cv2.cvtColor(cv2.inpaint(bgr, cinza, 7, cv2.INPAINT_TELEA), cv2.COLOR_BGR2RGB)
        sprite_arr[ry0:ry1, rx0:rx1] = sub
    sprite_arr = tapar_buracos(sprite_arr)
    if name == "parada":
        Image.fromarray(sprite_arr, "RGBA").save(OUT.parent.parent.parent / "arte/calopsita/parada_com_olhos.png", optimize=True)
        sprite_arr = apagar_olhos(sprite_arr)
    sprite = Image.fromarray(sprite_arr, "RGBA")
    sprite.save(OUT / f"{name}.png", optimize=True)
    print(name, sprite.size)
