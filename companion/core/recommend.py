"""Recommendation engine - mirrors the scoring formula used on the website."""


def clamp(v):
    return max(0, min(100, int(round(v))))


def gain_text(v):
    if v is None:
        return "—"
    return ("+" if v > 0 else "") + ("%.2f" % v) + "%"


def _pick_best_syn(ds, au_id, others):
    best = None
    for oid in others:
        p = ds.pair(au_id, oid)
        if p and (best is None or (p.get("gain") or 0) > (best.get("gain") or 0)):
            best = p
    return best


def score_candidate(ds, champ, au_meta, other_ids, owned_ids):
    aid = str(au_meta["id"])
    aug = ds.augment(aid) or {}
    slug = (champ or {}).get("slug")

    # 1) earnings: hero-specific first, then global
    earn_gain = aug.get("globalGain")
    earn_scope = "全局收益"
    hero_au = ds.hero_augment(champ, aid)
    if hero_au is not None and hero_au.get("gain") is not None:
        earn_gain = hero_au.get("gain")
        earn_scope = "本英雄收益"
    earn_score = clamp(((earn_gain or 0) + 2) / 15.0 * 100)

    # 2) fit: global champion gain list, else position inside hero's recommendation list
    fit_gain = None
    fit_rank = None
    fit_basis = ""
    for c in aug.get("champs") or []:
        if c.get("slug") == slug:
            fit_gain = c.get("gain")
            fit_rank = None
            fit_basis = "适配榜"
            break
    if fit_gain is not None:
        fit_score = clamp((fit_gain + 1) / 10.0 * 100)
    else:
        if hero_au is not None:
            fit_rank = hero_au.get("rank") or ((hero_au.get("_rarity_index") or 0) + 1)
            fit_basis = "本英雄推荐"
        fit_score = clamp(100 - (fit_rank - 1) * 4) if fit_rank else 40

    # 3) synergy with the other two candidates
    best_syn = _pick_best_syn(ds, aid, other_ids)
    syn_score = clamp(((best_syn.get("gain") or 0) + 3) / 13.0 * 100) if best_syn else 50

    # 4) tempo: available earlier = better, task-type slightly penalised
    stages = aug.get("stages") or []
    tempo = 60
    if 1 in stages:
        tempo = 85
    elif 2 in stages:
        tempo = 70
    elif stages:
        tempo = 55
    if aug.get("type") == "任务型":
        tempo -= 8
    tempo = clamp(tempo)

    # synergy with already-owned augments (now part of the score once at least one augment is owned)
    owned_combos = []
    best_owned = None
    for oid in owned_ids or []:
        p = ds.pair(aid, oid)
        if not p:
            continue
        partner = ds.augment(oid)
        item = {
            "partnerId": str(oid),
            "partnerName": (partner or {}).get("name") or ("#" + str(oid)),
            "gain": p.get("gain"), "win": p.get("win"), "sample": p.get("sample"),
        }
        owned_combos.append(item)
        if (p.get("sample") or 0) >= 300 and (best_owned is None or (p.get("gain") or -999) > (best_owned.get("gain") or -999)):
            best_owned = item
    owned_combos.sort(key=lambda x: -(x.get("gain") or 0))
    if owned_ids:
        if best_owned is not None:
            owned_syn_score = clamp(50 + (best_owned.get("gain") or 0) * 5.0)
        else:
            owned_syn_score = 50
    else:
        owned_syn_score = 50

    # an augment with no statistics yet (newly added card): keep it neutral instead of low-scoring it
    unrated = (earn_gain is None and fit_gain is None and fit_rank is None and best_syn is None and best_owned is None)
    if unrated:
        total = 50
    elif owned_ids:
        total = clamp(earn_score * .35 + fit_score * .20 + syn_score * .15 + owned_syn_score * .20 + tempo * .10)
    else:
        total = clamp(earn_score * .40 + fit_score * .25 + syn_score * .25 + tempo * .10)

    build = ds.build_for_augment(champ, aid)

    return {
        "id": aid,
        "name": au_meta.get("name") or aug.get("name") or aid,
        "icon": au_meta.get("icon") or aug.get("icon"),
        "rarity": au_meta.get("rarity") or aug.get("rarity"),
        "rarityCn": au_meta.get("rarityCn") or aug.get("rarityCn") or "",
        "total": total,
        "earnScore": earn_score, "fitScore": fit_score, "synScore": syn_score, "tempoScore": tempo,
        "earnGain": earn_gain, "earnScope": earn_scope,
        "fitGain": fit_gain, "fitRank": fit_rank, "fitBasis": fit_basis,
        "bestSyn": best_syn,
        "synPartner": _partner_name(ds, best_syn, aid),
        "stages": stages, "type": aug.get("type") or "即时型",
        "globalTier": aug.get("globalTier"), "globalRank": aug.get("globalRank"),
        "globalWinRate": aug.get("globalWinRate"), "pickRate": aug.get("pickRate"),
        "sample": (hero_au or {}).get("sampleCount") or aug.get("totalSample"),
        "ownedCombos": owned_combos, "ownedBestSyn": best_owned,
        "ownedSynScore": owned_syn_score, "unrated": unrated,
        "build": {
            "archetypeCn": (build or {}).get("archetypeCn") or "",
            "winRate": (build or {}).get("buildWinRate"),
            "sample": (build or {}).get("buildSample"),
            "six": (build or {}).get("six") or [],
            "order": (build or {}).get("order") or [],
        } if build else None,
        "reason": _reason(earn_scope, earn_gain, fit_gain, fit_rank, best_syn, stages, aug.get("type")),
    }


def _partner_name(ds, pair, my_id):
    if not pair:
        return ""
    if str(pair.get("a")) == str(my_id):
        return pair.get("bName") or ""
    return pair.get("aName") or ""


def _reason(earn_scope, earn_gain, fit_gain, fit_rank, best_syn, stages, aug_type):
    parts = ["%s %s" % (earn_scope, gain_text(earn_gain))]
    if fit_gain is not None:
        parts.append("适配增益 %s" % gain_text(fit_gain))
    elif fit_rank:
        parts.append("本英雄推荐第 %d 位" % fit_rank)
    else:
        parts.append("未进入适配榜")
    if best_syn:
        partner = ""
        if best_syn.get("aName") and best_syn.get("bName"):
            partner = ""
        parts.append("组合 %s（%s 局）" % (gain_text(best_syn.get("gain")), format(best_syn.get("sample") or 0, ",")))
    else:
        parts.append("无实测组合")
    if stages:
        parts.append("第 %s 轮可选" % "/".join(str(s) for s in stages))
    if aug_type:
        parts.append(aug_type)
    return "；".join(parts) + "。"


def recommend_candidates(ds, champ, aug_ids, owned_ids=None):
    """Score a 3-augment choice for a champion and return them sorted best-first."""
    aug_ids = [str(x) for x in aug_ids if x]
    owned_ids = [str(x) for x in (owned_ids or [])]
    result = []
    for aid in aug_ids:
        meta = ds.hero_augment(champ, aid) or ds.augment(aid)
        if not meta:
            continue
        others = [x for x in aug_ids if x != aid]
        result.append(score_candidate(ds, champ, meta, others, owned_ids))
    result.sort(key=lambda x: (-x["total"], -x["earnScore"],
                               -((x.get("ownedBestSyn") or {}).get("gain") or 0)))
    return result


def build_summary(ds, champ, owned_ids):
    """Current recommendation once some augments have been picked."""
    owned_ids = [str(x) for x in (owned_ids or [])]
    build = ds.best_build(champ, owned_ids)
    combos = []
    for i in range(len(owned_ids)):
        for j in range(i + 1, len(owned_ids)):
            p = ds.pair(owned_ids[i], owned_ids[j])
            if not p or (p.get("sample") or 0) < 300:
                continue
            a = ds.augment(owned_ids[i]) or {}
            b = ds.augment(owned_ids[j]) or {}
            combos.append({
                "aName": a.get("name") or owned_ids[i],
                "bName": b.get("name") or owned_ids[j],
                "gain": p.get("gain"), "win": p.get("win"), "sample": p.get("sample"),
            })
    combos.sort(key=lambda x: -(x.get("gain") or 0))
    owned = []
    for oid in owned_ids:
        au = ds.augment(oid) or {}
        hero_au = ds.hero_augment(champ, oid) or {}
        owned.append({
            "id": oid,
            "name": au.get("name") or hero_au.get("name") or oid,
            "icon": au.get("icon") or hero_au.get("icon"),
            "rarityCn": au.get("rarityCn") or hero_au.get("rarityCn") or "",
        })
    return {"build": build, "combos": combos, "owned": owned}


HEALER_SLUGS = {
    "aatrox", "soraka", "vladimir", "swain", "sylas", "drmundo", "warwick", "zac",
    "maokai", "senna", "nilah", "samira", "briar", "volibear", "kayn", "yone", "akali",
}


def refresh_suggestion(cands):
    """Advice for the reroll decision based on the three offered augments."""
    if not cands:
        return None
    if all(c.get("unrated") for c in cands):
        return {"kind": "neutral", "text": "新强化暂无统计，可自行判断或保留"}
    rated = [c for c in cands if not c.get("unrated")]
    if rated:
        cands = rated
    top = max(cands, key=lambda c: c.get("total") or 0)
    strong = (top.get("total") or 0) >= 74
    if not strong:
        strong = any((c.get("globalRank") or 999) <= 12 for c in cands)
    if not strong:
        strong = any(((c.get("bestSyn") or {}).get("gain") or 0) >= 8 for c in cands)
    if not strong:
        strong = any(((c.get("ownedBestSyn") or {}).get("gain") or 0) >= 7.0 for c in cands)
    has_owned_link = any(((c.get("ownedBestSyn") or {}).get("gain") or 0) > 0
                         for c in cands if not c.get("unrated"))
    weak = (all((c.get("total") or 0) < 50 for c in cands)
            and not any((c.get("globalRank") or 999) <= 30 for c in cands)
            and not has_owned_link)
    if strong:
        return {"kind": "keep", "text": "建议保留：这组有高价值强化"}
    if weak:
        return {"kind": "refresh", "text": "整体偏弱：有刷新可用刷新"}
    return {"kind": "neutral", "text": "中规中矩：可保留，也可考虑刷新"}


def enemy_advice(ds, enemy_names, build):
    """One-line item advice from the enemy team composition (Live Client API only)."""
    enemies = []
    for x in enemy_names or []:
        c = ds.champ_by_any(x)
        if c:
            enemies.append(c)
    if not enemies:
        return None
    ad = ap = heal = 0
    for e in enemies:
        if e.get("slug") in HEALER_SLUGS:
            heal += 1
        info = e.get("info") or {}
        atk, mag = info.get("attack") or 0, info.get("magic") or 0
        tags = e.get("tags") or []
        if mag > atk + 1 or ("Mage" in tags and atk <= mag):
            ap += 1
        elif atk > mag or any(t in tags for t in ("Marksman", "Fighter", "Assassin")):
            ad += 1
    item_tags = set()
    for it in (build or {}).get("seq") or (build or {}).get("six") or []:
        item_tags.update(it.get("tags") or [])
    tips = []
    if ad >= 3 and "护甲" not in item_tags:
        tips.append("敌方物理输出多，可补护甲装")
    if ap >= 3 and "法术护盾" not in item_tags and "魔抗" not in item_tags:
        tips.append("敌方魔法输出多，可补魔抗装")
    if heal >= 2:
        tips.append("敌方回复强，建议重伤")
    return " · ".join(tips[:2]) or None
