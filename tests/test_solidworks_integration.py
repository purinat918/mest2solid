"""Real SOLIDWORKS 2023 COM integration test (System 06 + End-to-End MVP)."""

from __future__ import annotations

from pathlib import Path

import pytest

from mesh2cad.cli import run_mvp_pipeline
from mesh2cad.models import LengthUnit


@pytest.mark.solidworks
def test_end_to_end_real_solidworks_sldprt(tmp_path: Path) -> None:
    from samples.generate_samples import make_lofted_duct

    stl_path = make_lofted_duct(tmp_path / "lofted_duct.stl")
    proj_dir = tmp_path / "duct_project"

    res = run_mvp_pipeline(
        input_mesh=stl_path,
        project_dir=proj_dir,
        unit=LengthUnit.MM,
        unit_confirmed=True,
        alignment="none",
        axis="Z",
        num_sections=5,
        strategy="adaptive",
        build_solidworks=True,
        create_2d_sketches=True,
        create_3d_curves=True,
        sw_visible=False,
    )

    sw = res["solidworks"]
    assert sw is not None
    assert sw.success is True
    assert sw.verified_reopen is True
    assert sw.file_exists is True
    assert sw.file_size_bytes > 20_000
    assert len(sw.planes_created) == 5
    assert len(sw.sketches_created) == 5
    assert len(sw.curves_created) == 5
    assert Path(sw.output_sldprt_path).suffix.lower() == ".sldprt"
    # Verify actual feature names inside re-opened SOLIDWORKS Feature Tree
    joined_tree = "\n".join(sw.feature_tree_tail)
    assert "REF_PLANE_Z_001" in joined_tree
    assert "SEC_Z_001_C01" in joined_tree
    assert "CURVE_SEC_Z_001_C01" in joined_tree
