"""Exercise the released compositor inside June's graph, shell and creator."""
import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.ui


def test_installed_artwork_and_repeated_graph_renders(page: Page) -> None:
    page.wait_for_selector("#canvas .skin-pack-instance")
    expect(page.locator(".view-pane[data-view=graph] > .unchartable-chrome")).to_have_count(1)
    assert page.evaluate("document.fonts.check('14px \"Unchartable Inter\"')")
    before = page.locator("#canvas .skin-pack-instance").count()
    for _ in range(3):
        page.locator("#btn-zoom-in").click()
        page.locator("#btn-zoom-out").click()
    assert page.locator("#canvas .skin-pack-instance").count() == before
    # Every library use remains namespaced and resolves, after rebuilding the same SVG.
    assert page.evaluate("""() => [...document.querySelectorAll('#canvas use')].every(use =>
      document.getElementById(use.getAttribute('href').slice(1)))""")
    expect(page.locator("#canvas .skin-pack-instance[data-state=running]").first).to_be_visible()


def test_creator_resizing_and_independent_states(page: Page, console_base_url: str) -> None:
    page.goto(console_base_url + "/creator")
    page.wait_for_selector("#creator-flow .skin-pack-instance")
    expect(page.locator("#creator-flow .family-flowchart")).to_have_count(6)
    page.locator("#door-width").fill("240")
    expect(page.locator("#door-width-out")).to_have_text("240")
    expect(page.locator("#creator-skins .symbol-door")).to_have_count(3)
    assert page.evaluate("""async () => {
      const {loadSkin, appendSkinnedGlyph, disposeSkinInstances} = await import('/static/skin.js');
      const pack = await loadSkin();
      const make = () => { const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
        document.body.append(svg); return svg; };
      const a=make(), b=make();
      appendSkinnedGlyph(a,pack,{glyph:'door',frontier:'failed',w:64,h:32});
      appendSkinnedGlyph(b,pack,{glyph:'chamber',frontier:'running',w:100,h:48,selected:true});
      const state=b.querySelector('.skin-pack-instance').dataset.state;
      disposeSkinInstances(a); a.replaceChildren();
      const valid=[...b.querySelectorAll('use')].every(use=>
        document.getElementById(use.getAttribute('href').slice(1)));
      const selected=b.querySelector('.selection-outline') !== null;
      disposeSkinInstances(b); a.remove(); b.remove();
      return state==='running' && valid && selected;
    }""")


def test_chrome_rebinding_and_canceled_input(page: Page) -> None:
    page.wait_for_selector(".unchartable-chrome .skin-pack-instance")
    button = page.locator("#btn-zoom-in")
    button.dispatch_event("pointerdown", {"button": 0})
    expect(button.locator(".skin-pack-instance")).to_have_attribute("data-state", "pressed")
    button.dispatch_event("pointercancel")
    expect(button.locator(".skin-pack-instance")).not_to_have_attribute("data-state", "pressed")
    page.evaluate("""() => {
      const shape = document.createElement('div');
      shape.id='dynamic-shape'; shape.className='shape hard';
      document.body.append(shape);
    }""")
    shape = page.locator("#dynamic-shape")
    expect(shape.locator(".symbol-door")).to_have_count(1)
    shape.evaluate("el => el.className='shape soft'")
    expect(shape.locator(".symbol-chamber")).to_have_count(1)
    expect(shape.locator(".symbol-door")).to_have_count(0)
    shape.evaluate("el => el.className=''")
    expect(shape.locator(".unchartable-chrome")).to_have_count(0)
    expect(shape).not_to_have_class("unchartable-host")
