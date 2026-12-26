"""Validate role preferences and resolve them against a local T3 model catalog."""

from __future__ import annotations

from typing import Any, Iterator

_EFFORT_OPTIONS = ("reasoningEffort", "thought_level", "variant", "effort")


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or not value.strip().isprintable():
        raise ValueError(f"{field} 必须是单行非空字符串")
    return value.strip()


def normalize_chain(role: dict) -> list[dict]:
    """Keep the historical primary only for roles without an explicit binding."""
    if not isinstance(role, dict):
        raise ValueError("岗位配置必须是对象")
    primary = role.get("model_binding", {"provider": "antigravity", "model": "gemini-4-neon", "effort": "xhigh"})
    fallbacks = role.get("model_fallbacks", [])
    if not isinstance(fallbacks, list):
        raise ValueError("model_fallbacks 必须是数组")
    chain = []
    seen = set()
    for index, entry in enumerate([primary, *fallbacks]):
        field = f"model_fallbacks[{index - 1}]" if index else "model_binding"
        if not isinstance(entry, dict):
            raise ValueError(f"{field} 必须是模型配置对象")
        provider = _text(entry.get("provider"), f"{field}.provider")
        model = _text(entry.get("model"), f"{field}.model")
        effort = _text(entry.get("effort", "default"), f"{field}.effort")
        if (provider, model) in seen:
            raise ValueError(f"{field} 重复指定了同一实例的模型 {provider} / {model}")
        seen.add((provider, model))
        chain.append({"provider": provider, "model": model, "effort": effort})
    return chain


def _disabled(entry: dict) -> bool:
    # T3's constraints list describes blocking provider conditions. Permission
    # to delegate a child task is a different capability from running a role.
    return bool(entry.get("constraints") or entry.get("disabled")
                or entry.get("enabled") is False or entry.get("available") is False)


def _enabled_providers(providers: list) -> Iterator[tuple[str, dict]]:
    if not isinstance(providers, list):
        raise ValueError("providers 必须是数组")
    for provider in providers:
        if not isinstance(provider, dict):
            raise ValueError("提供商配置必须是对象")
        if _disabled(provider):
            continue
        count = provider.get("omittedModels")
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("omittedModels 必须是非负整数或 null")
        # Only full T3 entries report omitted models. Compact rows use provider.
        instance = provider.get("providerInstanceId", None if count else provider.get("provider"))
        yield _text(instance, "providerInstanceId"), provider


def partial_providers(providers: list) -> list[str]:
    """List the enabled T3 instances whose catalog needs a more specific query."""
    return sorted({instance for instance, entry in _enabled_providers(providers) if entry.get("omittedModels")})


def _effort_options(model: dict) -> tuple[str, list[str], str]:
    """Read an advertised reasoning option or its compact catalog equivalent."""
    option_id = model.get("option_id", "")
    values = model.get("efforts", [])
    default = model.get("effort")
    if "options" in model:
        options = model["options"]
        if options is None:
            options = []
        if not isinstance(options, list) or not all(isinstance(o, dict) for o in options):
            raise ValueError("模型 options 必须是对象数组")
        option = next((o for o in options if o.get("id") in _EFFORT_OPTIONS), {})
        option_id = option.get("id", "")
        values = option.get("values", [])
        default = option.get("default")
    if not option_id:
        return "", [], "default"
    if option_id not in _EFFORT_OPTIONS or not isinstance(values, list):
        raise ValueError("无效的推理参数 option_id 或档位列表")
    efforts = []
    for value in values:
        if isinstance(value, bool):
            continue
        value = _text(value, "推理档位")
        if value not in ("default", "t3:default") and value not in efforts:
            efforts.append(value)
    return option_id, efforts, default if default in efforts else "default"


def normalize_catalog(providers: list) -> list[dict]:
    """Flatten provider capabilities, keeping only fields needed for selection and display."""
    from ai_team_hub.core import infer_context_tier

    catalog = {}
    for instance, provider in _enabled_providers(providers):
        driver = _text(provider["driverKind"], "driverKind") if provider.get("driverKind") else ""
        models = provider.get("models", [provider])
        if not isinstance(models, list):
            raise ValueError("models 必须是数组")
        for entry in models:
            if not isinstance(entry, dict):
                raise ValueError("模型目录项必须是对象")
            if _disabled(entry):
                continue
            model = _text(entry.get("id", entry.get("model")), "model.id")
            option_id, efforts, effort = _effort_options(entry)
            label = _text(entry.get("label") or model, "model.label")
            if "models" in provider:
                label = f"{instance} · {label}"
            row = {
                "provider": instance, "driverKind": driver, "model": model, "label": label,
                "option_id": option_id, "efforts": efforts, "effort": effort,
                "context_tier": infer_context_tier(instance, model),
            }
            key = (instance, model)
            if key in catalog and catalog[key] != row:
                raise ValueError(f"模型目录存在冲突的重复配置 {instance} / {model}")
            catalog[key] = row
    return list(catalog.values())


def select_model(
    role: dict,
    models: list | None,
    *,
    unavailable: dict[tuple[str, str], str] | None = None,
    start_index: int = 0,
) -> dict:
    """Plan a single launch attempt. A catalog match is not proof of execution."""
    if type(start_index) is not int or start_index < 0:
        raise ValueError("start_index 必须是非负整数")
    chain = normalize_chain(role)
    catalog = {(m["provider"], m["model"]): m for m in normalize_catalog([] if models is None else models)}
    skipped = []
    incomplete = False
    for index in range(start_index, len(chain)):
        binding = chain[index]
        key = (binding["provider"], binding["model"])
        effort = binding["effort"]
        model = catalog.get(key)
        if unavailable and key in unavailable:
            reason = _text(unavailable[key], "跳过原因")
        elif model is None:
            reason = "目录未列出，需补充核对"
            incomplete = True
        elif effort != "default" and effort not in model["efforts"]:
            reason = f"目录未声明推理档位 {effort}"
        else:
            options = {} if effort == "default" else {model["option_id"]: effort}
            return {
                "status": "ready", "index": index, "binding": binding,
                "modelSelection": {"instanceId": key[0], "model": key[1], "options": options},
                "skipped": skipped, "reason": "匹配主模型" if index == 0 else f"匹配第 {index} 个备用模型",
            }
        skipped.append({"index": index, "reason": reason})
    return {
        "status": "exhausted", "index": None, "binding": None, "modelSelection": None,
        "skipped": skipped, "reason": "目录未列出全部候选，需补充核对" if incomplete else "没有剩余的匹配模型",
    }
