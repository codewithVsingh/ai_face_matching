# Three homepage design concepts

14 December 2026 · Written visual specifications for Approval Gate 1

All copy is draft. EventLens and its existing symbol remain placeholders; no final name/logo/tagline is proposed. These are documentation moodboards and wireframes, not executable prototypes. All proposed layouts can use Astro/HTML/CSS with zero client JavaScript. References are linked for study; their assets/layouts are not licensed for reuse by a reference link.

## A — Premium editorial photography

**Rationale:** Make the site feel like a carefully edited photography publication. Best for a studio-focused introduction, but product education must work harder to avoid looking like a photographer portfolio.

Text moodboard: ivory paper · rich plum type · quiet captions · long vertical photograph · fine horizontal rules · unhurried reading rhythm.

| Element | Visual specification |
|---|---|
| Palette | Ivory `#F6F1E8`, white `#FFFFFF`, plum `#382C36`, muted brown `#675B55`, ochre `#8D541E`; ochre only sparingly |
| Typography | Georgia/Palatino serif headlines, system sans body; H1 76px desktop / 42px mobile; sentence case; body 18px |
| References | [Pic-Time](https://www.pic-time.com/) gallery presentation; [Julie Cate Christman](https://www.juliecate.com/) figure captions/event storytelling; [Lapa photography](https://www.lapa.ninja/category/photography/) collection; conceptual references, not copied layouts |
| Hero | 42/58 text/photo split; headline “Give the moments a place to be found.” with explicit event-gallery subhead; one tall authorised adult-event photograph |
| Navigation | Slim full-width wordmark row, four plain links and one filled action; For audience links in native disclosure |
| Feature style | Alternating photo essay and annotated product crop; small numbered caption rail; avoid repeated card boxes |
| Photography | Candid celebration and photographer at work; warm but natural light; no beauty retouching or fake client association |
| Buttons / icons | Plum solid with ivory text, outlined secondary, 6px radius; simple 20px line icons only where useful |
| Motion | Image border/opacity hover, ≤160ms; all content present at first paint; no scroll reveal dependency |
| Performance | One hero image, two below-fold story images; initial media target ≤250KB at chosen desktop size; no video |

Desktop 1440px: content 1200px, side margins 120px, 12 columns, 24px gaps. Hero text in columns 1–5, portrait photo in 7–12; caption under image rather than text over it. Above-fold goal: category, draft H1, short explanation, primary/secondary actions and at least the focal portion of the photograph.

```text
[ Existing mark     Product   For   How it works   Trust   Sign in   Get started ]
| EVENT PHOTO GALLERIES       |                                      |
| Give the moments           |  4:5 candid event photo               |
| a place to be found.       |  unobstructed faces / no text overlay |
| Explicit product subhead   |                                      |
| [Get started] [How it works]   caption: authorised sample image     |
------------------------------------------------------------------------
| Upload / Organise / Share       narrow product capture + captions      |
| A gallery told in chapters      alternating album story + photo       |
| Photographer / Guest journeys  two editorial columns                  |
| Three trust facts              compact rule-separated text            |
| 4 FAQ disclosures              closing CTA + compact footer           |
```

Mobile 390px: 20px gutters, one column; category → H1 → explanation → actions → landscape crop of the same hero where consented crop is viable → caption. No absolute overlap. Action labels wrap/full width at narrow widths; photograph 4:3 to keep the first product explanation reasonably close. Features alternate full-width images and captions; audience routes are stacked text links. At 768px, use single-column hero with a wider landscape image, then two-column supporting stories. **Advantage:** distinctive photographic craft. **Disadvantage:** weaker immediate technology explanation and greater dependence on exceptional image rights/quality.

## B — Intelligent photography technology

**Rationale:** Make the upload-to-gallery product operation immediately legible. Best for product evaluation and business audiences; needs real human photography to avoid becoming a generic software landing page.

Text moodboard: cool white canvas · navy typography · cobalt action · precise grid · true product crop · small numbered labels · one bright event photograph as context.

| Element | Visual specification |
|---|---|
| Palette | Canvas `#F7F9FC`, navy `#142238`, white `#FFFFFF`, muted slate `#526076`, cobalt `#234CCD`; no full-page blue gradients |
| Typography | System sans throughout; H1 68px/1.04 desktop, 40px/1.12 mobile, 650–700 weight; tabular numerals for stage numbers |
| References | [Linear](https://linear.app/) product narrative, [Stripe](https://stripe.com/) job/product hierarchy, [Adobe Lightroom](https://www.adobe.com/products/photoshop-lightroom.html) tool/photo relationship |
| Hero | Copy at top left and a wide genuine upload/gallery product capture below; narrow event photograph alongside, all captions outside UI |
| Navigation | Product/For native disclosures; How it works, Privacy, Contact; Sign in and Get started with clear hierarchy |
| Feature style | Asymmetric two-panel operation sections: upload processing, permissions, discovery; one controlled bento moment only |
| Photography | Adult conference, photographer workstation and professional event; no stock robot/AI illustration |
| Buttons / icons | Cobalt solid, navy outline, 8px radius; 1.5px stroke icons; numbered process rather than animated diagrams |
| Motion | 120–160ms state/hover changes; static SVG connections; no auto-playing carousel |
| Performance | Product captures must be cropped/responsive; raster UI text still repeated as live captions; no screenshot so large it dominates LCP |

Desktop 1440px: 1200px content, header 76px; 820px-wide UI scene and 320px-wide image column with 40px separation. Hero headline max 15 characters per line only where it reads naturally; no manually forced breaks across all widths.

```text
[ Existing mark     Product v   For v   How it works   Privacy   Contact   ... ]
| Event photo delivery, clearly organised.       [Get started] [Walkthrough] |
| Verified workflow subhead                                                   |
| [wide upload/gallery capture — sample data] | [adult event photograph]     |
| 01 Upload → 02 Organise → 03 Share → 04 Optional discovery → 05 Download     |
| Processing + organisation story: cropped screenshot with readable caption  |
| Permission controls: large interface crop + three concrete annotations     |
| Photographer / organiser routes + guest instructions                       |
| Trust lifecycle summary   | FAQ → final action → footer                    |
```

Mobile: headline/actions precede a tightly cropped UI figure; the event image follows in the next content section. Show only one legible interface region at a time, never shrink a full desktop dashboard to 350px. Numbered process is a vertical ordered list. At 768px, two-column captions but a full-width screenshot. **Advantage:** strongest immediate operational clarity. **Disadvantage:** can resemble a dashboard/template and hides emotion if screenshots dominate. Existing portal captures may not yet sustain a premium visual story without careful cropping, which must not fabricate new controls.

## C — Human moments meet intelligent technology — recommended

**Rationale:** Let photography earn attention and the actual product explain how the service works. The existing warm tokens give a starting point; the composition and storytelling become much richer without changing the portal.

Text moodboard: warm paper · charcoal editorial headline · ember action · one candid focal photo · a small real gallery crop · precise captions · a continuous numbered journey.

| Element | Visual specification |
|---|---|
| Palette | Paper `#FAF8F5`, white `#FFFFFF`, ink `#1C1917`, muted `#625B52`, ember `#C2410C`, sage `#2F6B45` for factual statuses only |
| Typography | Georgia/Palatino headlines with system sans body/UI; H1 clamp 40–72px; body 17–19px/1.65; product captions 14px |
| References | [Pixieset](https://pixieset.com/) photography/product relationship, [Pic-Time](https://www.pic-time.com/) image quality, [Linear](https://linear.app/) functional demonstration; original arrangement |
| Hero | 44/56 text/photo composition; 4:5 candid photo plus one modest gallery crop at its lower edge, visibly captioned “Sample event · product walkthrough” |
| Draft H1 | “Event galleries. A simpler way to find your photos.” Product explanation and limitations follow as live text |
| Navigation | Understated 76px header, Product and For disclosures; direct How it works/Privacy/Contact; Sign in text and Get started solid |
| Feature style | Continuous journey first; broad photo/product editorial story; one asymmetric capabilities layout; audience split; compact trust/FAQ |
| Photography | Adult wedding, conference and celebration represented across page; authentic movement, varied skin tones, minimal conspicuous posing; rights recorded |
| Buttons / icons | Ember solid, white/ink outline, plain underlined text links; 8px radius; no glowing borders; original line icons or existing mark |
| Motion | Optional 160ms hover colour/image scale ≤1.015; reduced-motion removes transforms. No entrance delay, parallax, pointer following or continuous motion |
| Performance | One high-priority responsive hero, small companion crop, lazy stories; initial media budget ≤300KB mobile / ≤450KB desktop including UI crop; target, not measured |

Desktop 1440px: 1200px content, 120px outer gutters, 24px grid gaps. Hero text about 490px wide; image region about 610px wide. A 240–280px gallery crop may overlap the image but never the copy or image faces. Its caption and alt text explain it is sample data. If any illustrative composition changes real UI, label it “Illustrative workflow,” not “Product screenshot.” No metric/accuracy badges or simulated “online/live” proof.

```text
[ EventLens*    Product v   For v   How it works   Privacy   Contact   Sign in  [Get started] ]
| EVENT GALLERIES FOR PHOTOGRAPHERS |                                  |
| Event galleries.                 |  Authorised candid event image   |
| A simpler way to                 |                                  |
| find your photos.                |     +-----------------------+    |
| Upload / organise / optional     |     | actual gallery crop   |    |
| discovery explanation           |     | sample data, no token |    |
| [Get started] [How it works]     |     +-----------------------+    |
| Guest? Use your event link.      |      visible sample caption      |
---------------------------------------------------------------------------------------
| 01 Upload + process  ── 02 Organise + share ── 03 Browse + optional selfie ── 04 Save |
| Large gallery figure           | Your event, organised for delivery.                    |
|                                | Albums, processing, permitted downloads                |
| One wide sharing-control panel | Small watermark story | Download detail               |
| Photographer editorial route  | Organiser route + guest instructions                   |
| Three short trust facts        | Link to complete lifecycle and bystander limits        |
| Four native FAQ disclosures    | Explore full FAQ                                        |
| Quiet closing invitation, Get started / configured enquiry, compact footer             |
```

Mobile 390px, 20px gutters:

```text
| EventLens*          Menu |
| Event galleries for     |
| photographers           |
| H1 at 42px; 3–4 lines   |
| Plain product explanation|
| [Get started]           |
| How it works →          |
| Guest event-link note   |
| Candid photo 4:3        |
| Gallery crop beneath it |  no overlap or floating cover
| Sample caption          |
| 01 Upload and process   |
| 02 Organise and share   |
| 03 Optional discovery   |
| 04 Permitted downloads  |
| Product story / figure  |
| Audience text routes    |
| 3 trust statements      |
| FAQ native details      |
| Closing action / footer |
```

At 320px use 16px gutters, 38–40px H1 and full-width primary action. At 430px actions may share a row only when labels fit. At 768px retain the menu and a single-column hero; at 1024px image and text may split if the copy has ≥380px. Desktop menu starts at 1100px. At 1920px content stays capped; backgrounds extend, photos do not stretch into huge downloads. DOM reading order follows the mobile order. No essential content appears only on hover.

**Advantages:** communicates craft and real functionality, accommodates multiple event types, supports zero-JS performance and preserves brand continuity. **Disadvantages:** needs both licensed photography and trustworthy product captures; overlays require careful mobile simplification. The rights/source register is a dependency, not an invitation to use customer photos.

## Comparison and decision

These ratings are internal design judgement, not measured customer preference.

| Criterion | A | B | C |
|---|---|---|---|
| Emotional photography | Strong | Moderate | Strong |
| Immediate product comprehension | Moderate | Strong | Strong |
| Current implementation truthfulness | Good with captions | Good with real captures | Good with real captures and limits |
| Risk of looking generic | Portfolio confusion | SaaS/dashboard confusion | Lower if composition is restrained |
| Asset effort | High photography | High UI evidence | Balanced, still material |
| Static-first feasibility | Excellent | Excellent | Excellent |

Recommend C with the operational clarity of B and the editorial discipline of A. Owner selection is required before source-code implementation. An isolated visual prototype can be a separately approved next step if written specifications are insufficient for selection.
