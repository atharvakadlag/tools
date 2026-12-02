import pytest

from reviewer.config import Config, load_config


def write(tmp_path, text):
    p = tmp_path / "config.toml"
    p.write_text(text)
    return p


def test_profile_for_model_name(tmp_path):
    cfg = load_config(write(tmp_path, '''
default_profile = "default"
[profiles.default]
min_severity = "low"
min_confidence = 0.5
[profiles."glm5.3"]
min_severity = "high"
min_confidence = 0.8
'''))
    assert cfg.profile_for("glm5.3").min_severity == "high"
    assert cfg.profile_for("gemma4").min_severity == "low"


def test_load_config_defaults(tmp_path):
    cfg = load_config(tmp_path / "missing.toml")
    assert isinstance(cfg, Config)
    assert cfg.max_steps == 15
    assert cfg.concurrency == 3
    assert {"*.lock", "package-lock.json", "*.min.js"} <= set(cfg.ignore)
    assert cfg.review.model == "sarvam-105b"
    assert cfg.review.base_url.endswith("/v2/chat/completions")
    assert cfg.review.header == "api-subscription-key"


def test_none_path_gives_defaults():
    assert load_config(None).max_steps == 15


def test_unknown_severity_rejected(tmp_path):
    with pytest.raises(ValueError):
        load_config(write(tmp_path, '[profiles.default]\nmin_severity = "huge"\n'))


def test_confidence_out_of_range_rejected(tmp_path):
    with pytest.raises(ValueError):
        load_config(write(tmp_path, '[profiles.default]\nmin_confidence = 1.5\n'))


def test_missing_default_profile_rejected(tmp_path):
    with pytest.raises(ValueError):
        load_config(write(tmp_path, 'default_profile = "nope"\n'))


def test_verify_stage_can_use_different_model(tmp_path):
    cfg = load_config(write(tmp_path, '[verify]\nmodel = "glm5.3"\n'))
    assert cfg.review.model == "sarvam-105b"
    assert cfg.verify.model == "glm5.3"


def test_max_tokens_default_and_override(tmp_path):
    assert load_config(None).review.max_tokens == 32000
    cfg = load_config(write(tmp_path, '[review]\nmax_tokens = 8000\n'))
    assert cfg.review.max_tokens == 8000 and cfg.verify.max_tokens == 8000
