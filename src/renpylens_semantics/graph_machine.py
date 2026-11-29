"""Current-text rendering and a compatibility entry to optional native prediction."""
from .evaluation import make_evaluation, _default_format_text, _default_strip_text_tags
from .text_sources import say_segment

_translator_format_text = _default_format_text
_translator_strip_text_tags = _default_strip_text_tags


def render_segment(renpy, statement, displayed=None, translate=False):
    context = make_evaluation(renpy)
    try:
        def text(source, strip=True):
            return context.text_value(source, strip=strip, translate=translate)
        return say_segment(renpy, statement, text, displayed=displayed,
            styled=lambda raw: context.text_value(raw, strip=False, translate=translate, preserve_styles=True))
    except (context.Stop, KeyError, TypeError, ValueError, IndexError) as error:
        raise ValueError(str(error))


class _TextSource(object):
    def __init__(self, text):
        self.what = text
        self.who = None


def render_text(renpy, text):
    return render_segment(renpy, _TextSource(text), translate=True)["source"]


def predict(
    renpy,
    current,
    limit=None,
    branch_limit=None,
    max_steps=1500,
    time_budget=0.05,
    choice_selector=None,
    input_provider=None,
    screen_selector=None,
    random_provider=None,
    stop_selector=None,
    state_names=None,
    label_observer=None,
    services=None,
):
    import os
    from .native_prediction import load_prediction, unavailable_prediction
    archive = (getattr(renpy, "_renpylens_kernel_path", None)
               or os.environ.get("RENPYLENS_KERNEL_PATH")
               or os.path.join(getattr(getattr(renpy, "config", None), "gamedir", ""), "_renpylens_semantics.zip"))
    implementation, _status = load_prediction(archive)
    implementation = implementation or unavailable_prediction
    return implementation(renpy, current, limit=limit, branch_limit=branch_limit,
        max_steps=max_steps, time_budget=time_budget, choice_selector=choice_selector,
        input_provider=input_provider, screen_selector=screen_selector,
        random_provider=random_provider, stop_selector=stop_selector,
        state_names=state_names, label_observer=label_observer, services=services)
