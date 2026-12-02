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


def test_default_modes_full_trigger_and_flash():
    from reviewer.config import Config, mode_configs
    cfg = Config()
    modes = {name: (trigger, c, kind) for name, trigger, c, kind in mode_configs(cfg)}
    assert modes["full"][0] == "/run-atharva-review" and modes["full"][1].review.model == cfg.review.model and modes["full"][2] == "review"
    trigger, flash, kind = modes["rerview"]
    assert trigger == "/run-atharva-rerview" and kind == "followup"
    assert flash.review.model == flash.verify.model == "deepseekv4.1-flash-1017" and flash.passes == []
    assert cfg.review.model != "deepseekv4.1-flash-1017"  # deriving a mode never mutates the base config


def test_modes_come_from_toml(tmp_path):
    from reviewer.config import load_config, mode_configs
    p = tmp_path / "c.toml"
    p.write_text('trigger = "/go"\n[review]\nmodel = "glm5.3"\n[modes.rerview]\ntrigger = "/quick"\nmodel = "gemma4"\npasses = ["claims"]\n'
                 '[modes.slow]\ntrigger = "/slow"\nmodel = "glm5.3"\nverify_model = "gemma4"\n')
    got = {n: (t, c) for n, t, c, _ in mode_configs(load_config(p))}
    assert got["full"][0] == "/go" and got["rerview"][0] == "/quick" and got["slow"][0] == "/slow"
    assert got["rerview"][1].review.model == got["rerview"][1].verify.model == "gemma4" and got["rerview"][1].passes == ["claims"]
    assert got["slow"][1].verify.model == "gemma4" and got["slow"][1].review.model == "glm5.3"


def test_bad_mode_config_is_rejected(tmp_path):
    from reviewer.config import load_config
    for text in ['trigger = "nope"\n',                                         # must start with /
                 '[modes.a]\ntrigger = "/x"\n',                                  # model missing
                 '[modes.a]\ntrigger = "/run-atharva-review"\nmodel = "m"\n',    # clashes with the main trigger
                 '[modes.a]\ntrigger = "/x"\nmodel = "m"\npasses = ["nope"]\n',  # unknown pass
                 '[modes.a]\ntrigger = "/x"\nmodel = "m"\nbogus = 1\n']:         # unknown key
        p = tmp_path / "c.toml"
        p.write_text(text)
        with pytest.raises(ValueError):
            load_config(p)


def test_mode_kind_defaults_to_review_and_accepts_followup(tmp_path):
    from reviewer.config import load_config, mode_configs
    p = tmp_path / "c.toml"
    p.write_text('[modes.rerview]\ntrigger = "/again"\nmodel = "m"\nkind = "followup"\n[modes.slow]\ntrigger = "/slow"\nmodel = "m"\n')
    kinds = {n: k for n, _, _, k in mode_configs(load_config(p))}
    assert kinds == {"full": "review", "rerview": "followup", "slow": "review"}
    p.write_text('[modes.x]\ntrigger = "/x"\nmodel = "m"\nkind = "nope"\n')
    with pytest.raises(ValueError):
        load_config(p)
