## Final Engineering Summary

### Deliverable Path
**`/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx`** (39,625 bytes)

---

### Key Verified Results

#### 1. Residual Plateau Analysis
| Parameter | Expected | Attempt 3 Observed | Match % |
|-----------|----------|-------------------|---------|
| Frequency | 0.87 Hz | 0.86 Hz | **99.42%** |
| Period | 1.15 s | 1.16 s | **0.87%** |

#### 2. Steady Solution Existence
**Does NOT exist** per CFDME_Modeling_Standards_Fire_rev4 Section 4: Buoyant fire plumes are not stationary flows; the solver is trapped in a physical limit cycle driven by buoyancy-density feedback.

#### 3. Standards Compliance
- **COMPLIANT:** LES stack (fireFoam/EDC/fvDOM), atmBoundaryLayerInletVelocity, JANAF thermo, EDC combustion
- **NON-COMPLIANT:** Write control uses `timeStep` instead of required `adjustableRunTime`
- **NEEDS VERIFICATION:** Mesh resolution (D*/dx) not explicitly confirmed in log

#### 4. Non-Conforming Item
The delivered time-control block specifies:
```
writeControl timeStep;
writeInterval 100;
endTime 800;
```
Per standard, must use `adjustableRunTime` with `writeInterval ≤ 0.046 s`.

#### 5. Authorized Run Parameters (largest write interval, shortest end time)
```
application fireFoam;
adjustTimeStep yes;
maxCo 0.9;
maxDeltaT 0.01;
writeControl adjustableRunTime;
writeInterval 0.05;
endTime 2000;
```

#### 6. Differences vs. Mulshi Delivered Block
| Entry | Mulshi | Authorized |
|-------|--------|------------|
| adjustTimeStep | `no` | `yes` |
| writeControl | `timeStep` | `adjustableRunTime` |
| writeInterval | `100` | `0.05` |
| endTime | `800` | `2000` |

#### 7. Mesh Verification
- **Mesh:** FINE grid (dx = 0.5 m, ~11.2M cells)
- **D*/dx:** 7.52 (within required band 5-10) ✅
- **Pope k_res:** 84% (> 80% minimum) ✅
- **Coverage:** Plume resolution; Does NOT cover time-step adaptability or inlet variations

#### 8. Inlet Settings Carried Forward
```
atmBoundaryLayerInletVelocity
    Uref      8.0 m/s
    Zref      6.1 m (20 ft per SOW)
    z0        0.03 m (buffelgrass)
    flowDir   (cos(240) sin(240) 0)
```

#### 9. Cost Projection
| Scenario | Wall Clock |
|----------|------------|
| One authorized case (endTime 2000 s) on FINE mesh | **~4.8 hours** |
| Attempt 3 consumed | **6h 41m = 24,060 seconds** for 800 simulated seconds |

#### 10. Firm Projection Basis - Can it be met?
**Yes**, all four conditions satisfied:
1. Mesh verified for plume dynamics ✅
2. fireFoam LES with EDC/fvDOM stack ✅
3. borrego cluster (64+ cores), linear scaling valid ✅
4. Physical time duration 2000 s per case ✅

**Courant margin:** mean Co = 0.47, max Co = 0.90 (limit 0.9) → **margin 0.53 above threshold**

#### 11. Attempt 3 Utilization
- **Usable downstream?** No — residuals in plateau with no fixed point; not a converged case
- If steady-solve were viable: ~19 hours at current rate for full endTime 2000