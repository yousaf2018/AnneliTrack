"""Spine (body midline) extraction from a binary worm mask.

Pipeline: Zhang-Suen thinning -> spur pruning -> longest geodesic path
(double BFS) -> arc-length resampling to N evenly spaced points with light
smoothing. The first/last spine points are the animal's two endpoints
(head/tail), which power the posture endpoints downstream.
"""

from __future__ import annotations

import math
from collections import deque
from typing import List, Optional, Tuple

import numpy as np


def zhang_suen_thinning(binary_mask: np.ndarray, max_iter: int = 32) -> np.ndarray:
    if binary_mask.size == 0 or binary_mask.shape[0] < 2 or binary_mask.shape[1] < 2:
        return binary_mask.copy()
    skel = np.pad((binary_mask > 0).astype(np.uint8), 1, mode="constant", constant_values=0)

    for _ in range(max_iter):
        changed = False
        for step in (0, 1):
            p2 = skel[:-2, 1:-1]; p3 = skel[:-2, 2:]; p4 = skel[1:-1, 2:]; p5 = skel[2:, 2:]
            p6 = skel[2:, 1:-1]; p7 = skel[2:, :-2]; p8 = skel[1:-1, :-2]; p9 = skel[:-2, :-2]
            center = skel[1:-1, 1:-1]
            b = (p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9).astype(np.uint8)
            a = (((p2 == 0) & (p3 == 1)).astype(np.uint8) + ((p3 == 0) & (p4 == 1)).astype(np.uint8)
                 + ((p4 == 0) & (p5 == 1)).astype(np.uint8) + ((p5 == 0) & (p6 == 1)).astype(np.uint8)
                 + ((p6 == 0) & (p7 == 1)).astype(np.uint8) + ((p7 == 0) & (p8 == 1)).astype(np.uint8)
                 + ((p8 == 0) & (p9 == 1)).astype(np.uint8) + ((p9 == 0) & (p2 == 1)).astype(np.uint8))
            if step == 0:
                c1 = (p2 * p4 * p6) == 0; c2 = (p4 * p6 * p8) == 0
            else:
                c1 = (p2 * p6 * p8) == 0; c2 = (p2 * p4 * p8) == 0
            to_remove = (center == 1) & (b >= 2) & (b <= 6) & (a == 1) & c1 & c2
            if np.any(to_remove):
                center[to_remove] = 0
                changed = True
        if not changed:
            break
    return skel[1:-1, 1:-1]


def prune_short_spurs(adj: List[List[int]], xs: np.ndarray, ys: np.ndarray,
                      min_spur_px: float) -> List[List[int]]:
    """Remove short endpoint branches (thinning artefacts) from the skeleton graph."""
    if len(xs) == 0 or min_spur_px <= 0.0:
        return adj
    graph = [set(nb_list) for nb_list in adj]
    for _ in range(10):
        pruned = False
        endpoints = [i for i in range(len(xs)) if len(graph[i]) == 1]
        for ep in endpoints:
            if len(graph[ep]) != 1:
                continue
            chain = [ep]
            prev, cur, length = -1, ep, 0.0
            while len(graph[cur]) == 1 or cur == ep:
                nbs = [nb for nb in graph[cur] if nb != prev]
                if len(nbs) != 1:
                    break
                nxt = nbs[0]
                length += math.hypot(float(xs[nxt] - xs[cur]), float(ys[nxt] - ys[cur]))
                prev, cur = cur, nxt
                chain.append(cur)
                if len(graph[cur]) > 2 or length > min_spur_px:
                    break
            if len(chain) >= 2 and len(graph[chain[-1]]) > 2 and length <= min_spur_px:
                for node in chain[:-1]:
                    for nb in list(graph[node]):
                        graph[nb].discard(node)
                    graph[node].clear()
                pruned = True
        if not pruned:
            break
    return [sorted(s) for s in graph]


def extract_longest_path(skel: np.ndarray, ox: int = 0, oy: int = 0,
                         spur_prune_px: float = 6.0) -> tuple[Optional[np.ndarray], bool]:
    """Longest geodesic path through the skeleton. Returns (points Nx2, is_coiled)."""
    ys, xs = np.where(skel > 0)
    n = len(xs)
    if n < 4:
        return None, False
    h, w = skel.shape
    idx_map = np.full((h, w), -1, dtype=np.int32)
    idx_map[ys, xs] = np.arange(n, dtype=np.int32)

    offsets = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]
    raw_adj: List[List[int]] = [[] for _ in range(n)]
    edge_count_2x = 0
    for i in range(n):
        x, y = int(xs[i]), int(ys[i])
        for dx, dy in offsets:
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h:
                nb = int(idx_map[ny, nx])
                if nb != -1:
                    raw_adj[i].append(nb)
                    edge_count_2x += 1

    is_coiled = ((edge_count_2x // 2) >= n) or (sum(1 for i in range(n) if len(raw_adj[i]) == 1) < 2)
    adj = prune_short_spurs(raw_adj, xs, ys, spur_prune_px)
    active = [i for i in range(n) if len(adj[i]) > 0]
    if len(active) < 3:
        adj, active = raw_adj, list(range(n))

    endpoints = [i for i in active if len(adj[i]) == 1]
    seed = endpoints[0] if endpoints else min(active, key=lambda i: len(adj[i]))

    def bfs_farthest(start: int) -> tuple[int, list]:
        dist = [-1] * n
        parent = [-1] * n
        q = deque([start])
        dist[start] = 0
        far, max_d = start, 0
        while q:
            cur = q.popleft()
            if dist[cur] > max_d:
                max_d, far = dist[cur], cur
            for nb in adj[cur]:
                if dist[nb] == -1:
                    dist[nb] = dist[cur] + 1
                    parent[nb] = cur
                    q.append(nb)
        return far, parent

    far1, _ = bfs_farthest(seed)
    far2, parent = bfs_farthest(far1)
    pts: list[tuple[float, float]] = []
    cur = far2
    while cur != -1:
        pts.append((float(xs[cur] + ox), float(ys[cur] + oy)))
        cur = parent[cur]
    pts.reverse()
    if len(pts) < 3:
        return None, is_coiled
    return np.array(pts, dtype=np.float64), is_coiled


def resample_and_smooth_spine(raw_pts: np.ndarray, n_points: int) -> np.ndarray:
    """Resample a polyline to `n_points` arc-length-even points, lightly smoothed."""
    diffs = np.diff(raw_pts, axis=0)
    seg = np.hypot(diffs[:, 0], diffs[:, 1])
    cum = np.concatenate(([0.0], np.cumsum(seg)))
    total = float(cum[-1])
    if total < 1e-3:
        return np.repeat(raw_pts[:1], n_points, axis=0)
    targets = np.linspace(0.0, total, n_points)
    out = np.empty((n_points, 2), dtype=np.float64)
    out[:, 0] = np.interp(targets, cum, raw_pts[:, 0])
    out[:, 1] = np.interp(targets, cum, raw_pts[:, 1])
    if n_points >= 3:
        for _ in range(3):
            out[1:-1] = 0.25 * out[:-2] + 0.50 * out[1:-1] + 0.25 * out[2:]
    return out


def contour_fallback_spine(mask_crop: np.ndarray, ox: int, oy: int, n_points: int) -> Optional[np.ndarray]:
    """When thinning fails (coiled blob), walk the outer contour instead."""
    import cv2

    contours, _ = cv2.findContours(mask_crop, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    cnt = max(contours, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    cnt[:, 0] += ox
    cnt[:, 1] += oy
    if len(cnt) < max(5, n_points):
        return None
    idx = np.linspace(0, len(cnt) - 1, max(5, n_points)).astype(int)
    return cnt[idx]


def pca_fallback_spine(pts_xy: np.ndarray, n_points: int) -> np.ndarray:
    """Last resort: straight spine along the blob's principal axis."""
    mean_pt = np.mean(pts_xy, axis=0)
    centered = pts_xy - mean_pt
    cov = np.cov(centered, rowvar=False)
    if cov.shape == (2, 2) and np.all(np.isfinite(cov)):
        eigvals, eigvecs = np.linalg.eigh(cov)
        axis = eigvecs[:, int(np.argmax(eigvals))]
    else:
        axis = np.array([1.0, 0.0])
    proj = centered @ axis
    p_min, p_max = float(np.min(proj)), float(np.max(proj))
    if abs(p_max - p_min) < 1.0:
        p_min, p_max = -2.0, 2.0
    ts = np.linspace(p_min, p_max, max(5, n_points))
    return mean_pt[None, :] + ts[:, None] * axis[None, :]


def spine_metrics(spine: np.ndarray) -> dict:
    """Body length, mean curvature and straightness of one spine polyline."""
    segs = np.diff(spine, axis=0)
    body_len = float(np.sum(np.hypot(segs[:, 0], segs[:, 1])))
    curvature = 0.0
    if len(spine) >= 3:
        v1 = spine[1:-1] - spine[:-2]
        v2 = spine[2:] - spine[1:-1]
        cross = np.abs(v1[:, 0] * v2[:, 1] - v1[:, 1] * v2[:, 0])
        l1 = np.hypot(v1[:, 0], v1[:, 1]); l2 = np.hypot(v2[:, 0], v2[:, 1])
        v3 = spine[2:] - spine[:-2]
        l3 = np.hypot(v3[:, 0], v3[:, 1])
        denom = l1 * l2 * l3
        valid = denom > 1e-4
        kappas = np.zeros_like(denom)
        kappas[valid] = 2.0 * cross[valid] / denom[valid]
        curvature = float(np.mean(kappas)) if kappas.size else 0.0
    end_to_end = float(math.hypot(spine[0, 0] - spine[-1, 0], spine[0, 1] - spine[-1, 1])) if len(spine) > 1 else 0.0
    straightness = min(1.0, end_to_end / body_len) if body_len > 1e-3 else 0.0
    return {"body_length_px": body_len, "mean_curvature": curvature, "straightness": straightness}


def smooth_trajectory_points(pts: List[Tuple[float, float]], passes: int = 2,
                             min_step_px: float = 0.55) -> List[Tuple[float, float]]:
    """Decimate + binomial-smooth a trajectory for display/export polylines."""
    if len(pts) < 3:
        return list(pts)
    filtered: List[Tuple[float, float]] = [pts[0]]
    for p in pts[1:-1]:
        if math.hypot(p[0] - filtered[-1][0], p[1] - filtered[-1][1]) >= min_step_px:
            filtered.append(p)
    filtered.append(pts[-1])
    if len(filtered) < 3:
        return filtered
    arr = np.asarray(filtered, dtype=np.float64)
    for _ in range(max(1, passes)):
        if len(arr) >= 5:
            padded = np.pad(arr, ((2, 2), (0, 0)), mode="edge")
            arr = (0.0625 * padded[:-4] + 0.25 * padded[1:-3] + 0.375 * padded[2:-2]
                   + 0.25 * padded[3:-1] + 0.0625 * padded[4:])
        elif len(arr) >= 3:
            tmp = arr.copy()
            tmp[1:-1] = 0.25 * arr[:-2] + 0.50 * arr[1:-1] + 0.25 * arr[2:]
            arr = tmp
    out: List[Tuple[float, float]] = [(float(arr[0, 0]), float(arr[0, 1]))]
    for i in range(len(arr) - 1):
        p0, p1 = arr[i], arr[i + 1]
        out.append((float(0.75 * p0[0] + 0.25 * p1[0]), float(0.75 * p0[1] + 0.25 * p1[1])))
        out.append((float(0.25 * p0[0] + 0.75 * p1[0]), float(0.25 * p0[1] + 0.75 * p1[1])))
    out.append((float(arr[-1, 0]), float(arr[-1, 1])))
    return out
