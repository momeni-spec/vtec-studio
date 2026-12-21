"""Help > Models: the mathematical description of every model (v0.22.0), with the equations typeset by matplotlib
mathtext into inline SVG (no internet, no extra library). Display equations are written $$ ... $$ on their own line;
math_html() turns them into images. Every statement here follows the code: legacy/src/gnss_comb.py, slips.py,
calib.py (M0 re-solve, M3, geometries), m4.py (M4), P3_03_export Cell 5 (E4), ionex.py (GIM), PyTECGg 1.5.0 (M0),
storm.py (ROT, ROTI, dVTEC). No station name of the original study appears in Help (v0.21.15 rule)."""
from __future__ import annotations

import base64
import io
import re
from functools import lru_cache

MODELS_MATH = r"""
### Models - how VTEC is computed, step by step

Every model in VTEC Studio starts from the same levelled slant TEC and differs only in **how the instrumental biases
are separated from the ionosphere** and **how the vertical TEC is represented in space and time**. The chain is
explained first (sections 1-3), then each model (4-8), the reference (9), the uncertainties (10) and the list of
approximations (11). Symbols: $t$ time, $s$ satellite, $a$ continuous arc of one satellite, $i$ one observation
(satellite-epoch), 1 TECU = 10¹⁶ electrons m⁻².

---

#### 1. From the RINEX observables to slant TEC (all models)

**Geometry-free combinations.** With carrier phases $L_1, L_2$ (cycles), wavelengths $\lambda_j = c/f_j$ and codes
$C_1, C_2$ (m), the first-order ionospheric delay is $40.3\,\mathrm{STEC}/f^2$. The geometry (range, clocks,
troposphere) cancels in the differences, which are scaled to TECU by

$$\kappa=\frac{f_1^2\,f_2^2}{40.308\times10^{16}\,(f_1^2-f_2^2)}\quad[\mathrm{TECU\ m^{-1}}]$$

$$\Phi_4=\kappa\,(\lambda_1L_1-\lambda_2L_2)=\mathrm{STEC}+\kappa\,(\lambda_1N_1-\lambda_2N_2)+\varepsilon_\Phi,\qquad P_4=\kappa\,(C_2-C_1)=\mathrm{STEC}+B^s+B_r+\varepsilon_P$$

$\Phi_4$ is precise (mm noise) but carries an unknown ambiguity per arc; $P_4$ is absolute but noisy (multipath,
metre level) and carries the satellite and receiver differential code biases $B^s, B_r$ (in TECU:
$B=\kappa\,c\,\mathrm{DCB}$; 1 ns of GPS P1-P2 = 2.853 TECU). GPS uses $f_1=1575.42$, $f_2=1227.60$ MHz; GLONASS
(FDMA) uses $f_1=1602+0.5625\,k$ and $f_2=1246+0.4375\,k$ MHz with the frequency channel $k$ of each slot from the
navigation data (2 · Global data, L1.3). The constant 40.308 is PyTECGg's.

**Arcs and cycle slips.** A new arc starts at a data gap, at a receiver loss of lock, or at a cycle slip found by the
adaptive detector (slips.py): the Melbourne-Wübbena wide-lane step (median of 10 epochs after minus 10 before, in
wide-lane cycles) is tested against a noise model $\sigma_{MW}(S_1, \text{time since acquisition})$, and the
geometry-free step (line fits of 6 epochs before and after, TEC rate removed) is tested against the local
ionospheric activity $\sigma_{act}=1.4826\times$ running median of $|\Delta\Phi_4|$ over $\pm30$ epochs. A slip is
repaired when the L2 jump $\Delta N_2=(\Delta\Phi_4/\kappa-\lambda_1\Delta N_w)/(\lambda_1-\lambda_2)$ is resolvable
($\sigma\le0.15$ cycle); otherwise the arc is cut. An arc needs at least 30 epochs of code.

**Levelling (carrier-to-code).** The phase is shifted to the mean code level of its arc (plain mean, as PyTECGg):

$$\tilde L_i=\Phi_{4,i}-\langle\Phi_4-P_4\rangle_a=\mathrm{STEC}_i+(B^s+B_r)+e_a=\mathrm{STEC}_i+b_s+e_a$$

The ambiguity disappears; what remains is one constant per satellite, $b_s$ (satellite + receiver code bias; at one
station the receiver bias of each system cannot be separated from the satellite biases, so it is absorbed in every
$b_s$ - for GLONASS this also absorbs the channel-dependent receiver bias), plus the **levelling error** $e_a$ of the
arc = the arc mean of code multipath and noise. Its prior size was measured on the reference day
(P2_03 Cell 4) as a function of elevation and arc length:

$$\sigma_a=\sigma_{el}(\bar e_a)\left(\frac{\max(n_a,30)}{n_{ref}}\right)^{\beta}$$

with $\sigma_{el}$ interpolated between its values at 22.5° and 52.5° (GPS 0.93 / 0.55 TECU, GLONASS 0.60 / 0.30
TECU), $n_a$ the number of code epochs of the arc, $n_{ref}$ and $\beta$ from the frozen levelling table
(typically $n_{ref}=240$ epochs = 2 h, $\beta\approx-0.1$ to $-0.16$). Only epochs with elevation $\ge10°$ enter the fits.

---

#### 2. Geometry: pierce point and mapping function

The ionosphere is approximated by a **thin shell** of height $H$. The pierce point (IPP) is the exact intersection of
the line of sight with the sphere of radius $r_s$ (receiver ECEF position $\mathbf r$, unit line-of-sight
$\hat{\mathbf u}$ from elevation/azimuth):

$$\mathbf p=\mathbf r+d\,\hat{\mathbf u},\qquad d=-\hat{\mathbf u}\cdot\mathbf r+\sqrt{(\hat{\mathbf u}\cdot\mathbf r)^2-|\mathbf r|^2+r_s^2}$$

and the slant-to-vertical factor $m=\cos z'$ ($z'$ = zenith angle of the ray at the IPP) gives
$\mathrm{STEC}=\mathrm{VTEC}(\mathrm{IPP})/m$. Three geometries are used:

- **MSLM (main product, columns `_mslm`)** - CODE's modified single-layer mapping, $R_E=6371$ km, $H=506.7$ km,
  $\alpha=0.9782$, zenith angle at the receiver $z=90°-el$:

$$m_{MSLM}(z)=\cos\left[\arcsin\left(\frac{R_E}{R_E+H}\,\sin(\alpha z)\right)\right]$$

- **Thin shell 350 km (columns `_p350`, PyTECGg)** - IPP from PyTECGg `calculate_ipp`, mapping
  $m=\cos[\arcsin(\frac{6371}{6371+350}\cos el)]$.
- **True-radius shell (P3_05, height scan)** - shell radius $|\mathbf r|+H$, $m=\cos z'$ at the IPP, $H$ from 300 to
  1200 km, used only to find the effective height.

The mapping is the main approximation of every single-station method: a real ionosphere has vertical extent and
horizontal gradients along the ray. At low elevation $m$ is small and its error largest, which is why fits weight
the observations by $m^2$ and why P3_05 checks whether an offset grows with elevation (mapping) or not (level).

---

#### 3. The observation equation shared by M0, M3 and M4

$$\tilde L_i=\frac{V(t_i,\mathbf x_i)}{m_i}+b_{s(i)}+e_{a(i)}+\epsilon_i$$

$V(t,\mathbf x)$ is the vertical TEC at the pierce point $\mathbf x_i$. The models differ in the basis for $V$, in the
bias parameters, in the weights and in the priors. A **fundamental limitation** of one station: a constant added to
all $b_s$ can be compensated by changing the level of $V$; the two are separated only because $1/m$ changes with
elevation while $b_s$ does not. The daily common bias level is therefore uncertain (original study: day-to-day
scatter about 2.6 slant TECU in M3) - this is what M4 addresses.

---

#### 4. M0 - PyTECGg baseline (reference for comparison)

PyTECGg `calculate_tec` with its defaults: one free bias **per arc** $B_a$ (no satellite bias, no prior), and in every
**30-min batch** $k$ an independent polynomial in the differences of modified dip latitude (MoDip $\mu$) and
longitude between IPP and receiver:

$$m_i\tilde L_i=\sum_{j=0}^{4}a_{kj}\,\psi_j(\Delta\mu_i,\Delta\lambda_i)+m_iB_{a(i)},\qquad\psi=\frac{1}{1+|\Delta\mu|^{4}}\left[1,\ \Delta\lambda,\ \Delta\mu,\ \Delta\mu^2,\ \Delta\mu^3\right]$$

(polynomial degree 3 in $\Delta\mu$, linear in $\Delta\lambda$; $\Delta\lambda$ wrapped to $\pm180°$). The equations are
in the **vertical** and unweighted; per batch the polynomial coefficients are eliminated by a QR decomposition and the
arc biases, common to all batches, are solved from the stacked reduced systems. The vertical equivalent of a batch is
the zenith term: $\mathrm{VEq}_{M0}(k)=a_{k0}$ (one value per 30 min, column `veq_M0_pyt`). The program re-solves the
same model with its own code (`veq_M0_mslm`, and as a check: arc biases must agree with PyTECGg to 0.01 TECU).
Products: $\mathrm{STEC}_{M0}=\tilde L-B_a$, $\mathrm{VTEC}_{M0}=m_{350}\,\mathrm{STEC}_{M0}$.
**Approximations:** a free bias per arc absorbs part of the ionosphere of short arcs; independent batches give a
step-like VEq; no weighting by elevation.

---

#### 5. M3 - the program's calibration (one day at a time)

**Unknowns.** One bias $b_s$ per satellite (not per arc), one levelling error $e_a$ per arc with the prior
$e_a\sim\mathcal N(0,\sigma_a^2)$ of section 1, and a smooth surface

$$V(t,x,y)=\sum_{k=1}^{27}\sum_{p=1}^{10}c_{kp}\,B_k\!\left(\frac{t}{\Delta}\right)\varphi_p(x,y)$$

- **Time:** uniform cubic B-splines $B_k$ with knot spacing $\Delta=60$ min (24 h + 3 = 27 functions).
- **Space:** the 10 monomials $x^iy^{d-i}$, $d=0\dots3$ (cubic surface), in polar coordinates on the shell:
  $x=\rho\cos\lambda$, $y=\rho\sin\lambda$, $\rho=r_s\,\theta/1000$ km with $\theta=90°+\varphi_{IPP}$ (angular
  distance from the geographic South Pole, the frame of the original Antarctic study; Earth-fixed, longitude $\lambda$).
  At a northern station $\rho$ is large (about 19 units); the solver equilibrates the columns, so the fit is the same
  surface, but the basis is less well conditioned than near the pole.

**Estimator.** Weighted, penalised least squares (calib.py):

$$\min_{\mathbf c,\mathbf b,\mathbf e}\ \sum_i w_i\left(\tilde L_i-\frac{V(t_i,x_i,y_i)}{m_i}-b_{s(i)}-e_{a(i)}\right)^2+\mu\sum_{p}\frac{\|\mathbf D_2\,\mathbf c_{\cdot p}\|^2}{\Delta_h^{3}}+\sum_a\frac{e_a^2}{\sigma_a^2}$$

$\mathbf D_2$ = second differences of the spline coefficients (roughness in time, $\mu=1$, $\Delta_h=1$ h; the
configuration 60 min / cubic / $\mu=1$ was chosen by cross-validation with whole arcs left out, P2_04 Cell 2). The
weights are those of the residual expressed in the vertical:

$$w_i=\frac{m_i^2}{\sigma_{sys}^2\,F},\qquad F=1+2\sum_{k=1}^{K}\rho_k$$

$\sigma_{sys}$ = robust sd (1.4826 MAD) of the vertical residuals $r_i=m_i(\tilde L_i-\hat{\tilde L}_i)$ per
constellation; $F$ = integrated autocorrelation time of the residuals inside arcs (lags of 30 s summed up to the first
$\rho_k<0.05$, at most 240) - it inflates the variances because 30-s residuals are not independent. **Two passes:**
pass 1 with $\sigma=2$ TECU and $F=1$; then $\sigma_{sys}$ and $F$ are measured, residuals beyond $6\sigma_{sys}$ are
removed (column `used_M3`), and pass 2 gives the result. The normal matrix is equilibrated and solved by Cholesky
(a $10^{-11}$ ridge acts only on columns without data); its inverse is the covariance $\mathbf C$.

**Products.**
$\mathrm{STEC}_{M3}=\tilde L-(\hat b_s+\hat e_a)$, $\mathrm{VTEC}_{M3}=m\,\mathrm{STEC}_{M3}$ (every satellite and 30-s
epoch), and the **vertical equivalent above the station** every 5 min, the surface evaluated at the receiver:

$$\mathrm{VEq}(t)=\mathbf g(t)^{\top}\hat{\mathbf c},\qquad g_{kp}(t)=B_k(t/\Delta)\,\varphi_p(x_r,y_r),\qquad \sigma_{\mathrm{VEq}}(t)=\sqrt{\mathbf g^{\top}\mathbf C_{cc}\,\mathbf g}$$

M3 is fitted for each geometry (MSLM, p350) and also with GPS alone and GLONASS alone (the GPS - GLONASS
difference of VEq is a daily consistency check). **Approximations:** biases constant over the day; one smooth surface
(about 1000-km field of view, cubic in space, 60-min splines in time - structures shorter than about 1-2 h are
smoothed); the common level weakly determined (section 3).

---

#### 6. M4 - M3 with a running 31-day prior on the satellite biases (main product)

Hardware biases change slowly (weeks to months), the ionosphere does not. M4 is the M3 estimator of section 5 -
same surface, weights, arc priors, outlier rule, geometries - with one added term: a Gaussian prior on every
satellite bias, built from the **daily M3 biases** of the surrounding days:

$$b_s\sim\mathcal N\!\left(\bar b_s,\ s_s^2\right):\qquad \text{objective}\ +\sum_s\frac{(b_s-\bar b_s)^2}{s_s^2}$$

For day $d$ and satellite $s$ the window is $d-15\dots d+15$ (31 days, today included, days flagged by P3_01
excluded). The reference $\bar b_s$ is a clipped mean (values beyond $3\hat\sigma$ around the median removed, twice;
$\hat\sigma=1.4826$ MAD) and

$$s_s=\max\left(0.2\ \mathrm{TECU},\ \frac{\hat\sigma_s}{\sqrt{n_s}}\right),\qquad n_s\ge10\ \text{(else the bias stays free)}$$

In the normal equations this adds $1/s_s^2$ to the diagonal of $b_s$ and $\bar b_s/s_s^2$ to the right-hand side.
Effect: the daily level no longer jumps with the estimation noise of one day (original study: level term $L$
of section 10 from 1.99 to 1.30 TECU; POTS 2024: day-to-day sd 0.79 to 0.32 TECU), while a real change of the ionosphere is untouched because the
surface is still free. **Approximations:** biases assumed stable over $\pm15$ days (a receiver change, a satellite
manoeuvre or a firmware update inside the window biases the prior - such days should be flagged); the prior follows
the M3 level, so a seasonal error of the M3 level (e.g. from the shell height, P3_05) is kept by M4.

---

#### 7. E4 - storm-resolving VEq every 30 s

M3/M4 smooth in time. E4 keeps the M4 biases **fixed** (they are already removed in $\mathrm{VTEC}_{M4,i}$ of every
satellite) and solves at **every 30-s epoch** separately a local plane over the satellites in view
($el\ge10°$, rows used by M4):

$$\mathrm{VTEC}_{M4,i}=v_0+g_E\,x_i+g_N\,y_i+\epsilon_i,\qquad w_i=\sin^2 el_i$$

$x_i, y_i$ = east and north distance of the IPP from the station on the 506.7-km shell (azimuthal-equidistant, units
of 1000 km). A weak ridge keeps the gradient finite when all satellites are on one side:

$$\left(\mathbf A^{\top}\mathbf W\mathbf A+\lambda\,\mathrm{diag}(0,1,1)\right)\hat{\theta}=\mathbf A^{\top}\mathbf W\mathbf z,\qquad \lambda=\sum_i w_i\left(\frac{0.5\ \mathrm{TECU}}{5\ \mathrm{TECU}/1000\,\mathrm{km}}\right)^2$$

E4 $=\hat v_0$. With 5 or more satellites the plane is fitted; with 3-4 only the weighted mean ($g=0$); fewer: no
value. $\sigma_{E4}^2=s_0^2\,(\mathbf N^{-1})_{00}$ with $s_0^2=\sum w r^2/(n-p)$. Because the biases are those of M4,
E4 has the same level as M4; only the time resolution changes. **Approximations:** a plane over the field of view
(a curved or patchy ionosphere leaves residuals; at high latitude one-sided geometry is common); no time smoothing,
so the noise of individual satellites passes into E4.

---

#### 8. Derived quantities: satellite mean, differences, ROT, ROTI, dVTEC

- **Satellite mean** (P3_03 Cells 4-5): the plain mean of $\mathrm{VTEC}_{M4,i}$ over the satellites at an epoch.
  $d_1=$ satellite mean $-$ VEq, $d_2=$ E4 $-$ VEq (what the time smoothing removes), $d_3=$ GIM $-$ VEq.
- **ROT** (TECU/min) between consecutive 30-s epochs of the same satellite and the same arc, so every constant
  (biases, levelling) cancels; single-epoch jumps (undetected slips, spikes) are flagged and not used:

$$\mathrm{ROT}_k=\frac{\mathrm{STEC}_{M4,k}-\mathrm{STEC}_{M4,k-1}}{t_k-t_{k-1}}$$

- **ROTI** = standard deviation of ROT of one satellite in a window (default 5 min, $1/N$ as Pi et al. 1997):

$$\mathrm{ROTI}=\sqrt{\langle\mathrm{ROT}^2\rangle-\langle\mathrm{ROT}\rangle^2}$$

- **dVTEC** (storm page) $=\mathrm{E4}(t)-Q(\mathrm{UT})$, $Q$ = median of E4 at the same 15-min UT bin over the quiet
  reference days; dVTEC% $=100\,\mathrm{dVTEC}/Q$.

---

#### 9. Reference: CODE global ionosphere map (column `gim`)

IONEX maps $V_k$ every hour (2.5° x 5° grid). At the station (latitude $\varphi$, longitude $\lambda$) and time $t$
between maps $k$ and $k+1$ the program uses the IONEX **rotated-map** interpolation (Schaer et al. 1998): each map is
rotated with the Sun before the bilinear interpolation, then the two are weighted linearly in time:

$$V(t)=(1-w)\,V_k\!\left(\varphi,\ \lambda+\frac{360°\,(t-T_k)}{86400}\right)+w\,V_{k+1}\!\left(\varphi,\ \lambda+\frac{360°\,(t-T_{k+1})}{86400}\right),\qquad w=\frac{t-T_k}{T_{k+1}-T_k}$$

The RMS map is interpolated the same way (`gim_rms`). The GIM is a global model fitted to a few hundred stations
with a spherical-harmonic expansion of degree 15: it is smooth and can be poorly constrained where few stations
exist (polar regions, oceans). It is a reference, not the truth; the program never tunes its models to it.

---

#### 10. Uncertainties written in the product

- `sd_<model>_<geometry>` - formal sd of VEq from the covariance (section 5); it does **not** contain the
  uncertainty of the common level.
- `sdtot_<model>_<geometry>` $=\sqrt{\mathrm{sd}^2+L^2}$ - with the **level term** $L$ measured for each series
  (P3_03 Cell 1): the robust day-to-day sd of the daily mean (VEq - GIM) after a 31-day running median is removed.
  It is the honest uncertainty of the level of one day.
- E4: `sd_E4` (section 7) and `sdtot_E4` $=\sqrt{\sigma_{E4}^2+L_{M4}^2}$.
- `neg_flag` (v0.22.11; VEq M4 MSLM and E4): 0 = not negative, 1 = negative but consistent with zero
  ($v<0$, $v+2\,\mathrm{sdtot}\ge 0$), 2 = significantly negative ($v+2\,\mathrm{sdtot}<0$). Values are never clipped;
  a day with a value below $-\max(5,\,3\,\mathrm{sdtot})$ is "not usable" in the day-health table.

---

#### 11. Approximations and their size - summary

| Approximation | Where | Effect / how it is checked |
|---|---|---|
| Thin shell at one height | all models | effective height varies with season and latitude (P3_05: F04, F06, F07); a wrong height is aliased into the common level |
| Mapping function (MSLM / thin shell) | all models | largest at low elevation; elevation mask 10°, weights $m^2$; P3_05_E splits level vs mapping (F05) |
| First-order ionosphere only | combinations | higher-order terms neglected; their size on the reference day is shown in F27, F27g |
| Levelling = plain arc mean of phase - code | all models | levelling error $e_a$ estimated with a prior $\sigma_a$ (M3/M4); per-arc bias in M0 |
| Receiver bias absorbed in the satellite biases | all models | separate receiver DCB only through the GIM (L2.6, P3_04: F01, FO10) |
| Biases constant over a day (M3) / over 31 days (M4) | M3, M4 | day-to-day level scatter, P3_02 (F02, F03); flagged days out of the M4 window |
| Smooth surface (cubic in space, 60-min splines) | M3, M4 | short structures smoothed: E4 and $d_2$ show them (FE1-FE3) |
| Local plane at each epoch | E4 | residual rms and the plane/mean switch written per epoch |
| GIM interpolation | reference | GIM RMS given; poorly constrained regions noted in P3_02 |
"""


def _normalise(tex: str) -> str:
    """LaTeX habits that mathtext does not know: \\mathbf x -> \\mathbf{x}, \\le -> \\leq, \\text -> \\mathrm, ..."""
    tex = re.sub(r"\\(mathbf|mathcal|mathrm|hat|bar|tilde)\s+([A-Za-z])", r"\\\1{\2}", tex)
    tex = re.sub(r"\\(mathbf|mathcal)([A-Z])(?![A-Za-z])", r"\\\1{\2}", tex)
    tex = re.sub(r"\\le(?![a-z])", r"\\leq", tex)
    tex = re.sub(r"\\ge(?![a-z])", r"\\geq", tex)
    tex = re.sub(r"\\text\{([^{}]*)\}", lambda m: "\\mathrm{" + m.group(1).replace(" ", "\\ ") + "}", tex)
    return tex.replace("\\boldsymbol", "\\mathbf").replace("°", "^{\\circ}")


def _render(tex: str, size: int = 15, display: bool = True) -> tuple[str, int, int]:
    """LaTeX-like math (matplotlib mathtext) -> (PNG data URI at 2x resolution, display width, height in px).
    Display equations use full-size fractions (\\dfrac)."""
    tex = _normalise(tex)
    if display:
        tex = re.sub(r"\\frac(?=\{)", r"\\dfrac", tex)
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import mathtext, rcParams
    from matplotlib.font_manager import FontProperties
    buf = io.BytesIO()
    old = rcParams["mathtext.fontset"]
    try:
        rcParams["mathtext.fontset"] = "cm"
        mathtext.math_to_image(f"${tex}$", buf, prop=FontProperties(size=size), format="png", dpi=200)
    finally:
        rcParams["mathtext.fontset"] = old
    raw = buf.getvalue()
    w, h = int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")      # PNG IHDR
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii"), (w + 1) // 2, (h + 1) // 2


@lru_cache(maxsize=512)
def equation_html(tex: str, display: bool) -> str:
    try:
        uri, w, h = _render(tex, 15 if display else 12, display)
    except Exception:                                  # noqa: BLE001 - never break Help for one formula
        return f"<code>{tex}</code>"
    alt = tex.replace('"', "&quot;").replace("<", "&lt;")
    if display:
        return (f'<div class="vs-eq" style="overflow-x:auto;margin:6px 0 10px 0">'
                f'<img src="{uri}" alt="{alt}" title="{alt}" width="{w}" height="{h}" style="max-width:none"></div>')
    return (f'<img src="{uri}" alt="{alt}" title="{alt}" width="{w}" height="{h}" '
            f'style="vertical-align:middle;display:inline">')


def math_html(md: str) -> str:
    """$$...$$ (display, own line) and $...$ (inline) -> typeset images; everything else unchanged."""
    md = re.sub(r"^\$\$(.+?)\$\$\s*$", lambda m: equation_html(m.group(1).strip(), True), md, flags=re.M)
    return re.sub(r"(?<![\\$\w])\$([^$\n]+?)\$(?!\w)", lambda m: equation_html(m.group(1).strip(), False), md)


def failed_equations(md: str = MODELS_MATH) -> list[str]:
    """Formulas that mathtext cannot typeset (for the test)."""
    bad = []
    for tex in re.findall(r"^\$\$(.+?)\$\$\s*$", md, flags=re.M) + \
            re.findall(r"(?<![\\$\w])\$([^$\n]+?)\$(?!\w)", re.sub(r"^\$\$.+?\$\$\s*$", "", md, flags=re.M)):
        try:
            _render(tex.strip())
        except Exception as e:                         # noqa: BLE001
            bad.append(f"{tex[:60]}: {e}")
    return bad
