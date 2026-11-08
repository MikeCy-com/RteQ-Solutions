# RTEQ OS — Visual Website Builder and Global Design Settings

**Status:** Feature branch implementation. Requires GitHub CI and staging review before public deployment.

## Where the tools live

Open **Admin / CMS → Layout** to use the visual homepage canvas. Drag the section handle to reorder sections and drag nested solution/hero cards within a section. Click a section heading or description to edit the current language directly. The property form remains available for other fields (images, CTA links, content lists and visibility). Preview modes: desktop, tablet and mobile. Up/Down buttons remain available for keyboard and touch users.

Open **Admin / CMS → Design & typography** for global public-site fonts, heading and body sizes, line height, section spacing, card radius and maximum content width. Supported fonts are Manrope, Chakra Petch, Noto Sans, Inter and Roboto. The inline preview updates before saving. The public website uses these settings after the normal CMS review and publication process, in both English and Greek. CRM data screens are not restyled.

Open **Admin / CMS → Website Pages**, Training, Events, Partner Centres, or any editorial entry with blocks to use the bilingual visual block canvas. Drag blocks and feature/FAQ cards, edit the title/body inline, and adjust each block's background, alignment, padding, heading/body sizes and column count. These options are bounded design presets; the backend rejects custom CSS/HTML and unapproved values.

Open **Admin / CMS → Service Categories** to arrange the two public Services bands and the vehicle cards by drag-and-drop. Their order is part of the same approved site content, not a separate mutable page.

## Publication controls

1. Preview in the selected language.
2. Complete and check both English and Greek fields.
3. **Save Draft**. Nothing changes publicly at this stage.
4. **Submit for Review**, then an authorized `cms.publish` reviewer must approve and publish.
5. Check live website on desktop/tablet/mobile after deployment and publication. The public preview iframe in existing page editors still renders the **published site**; the new inline builder renders the **draft**. Do not mistake one for the other.

## Scope and limits

This is a **safe, structured visual editor**: move existing homepage sections, add typed blocks, edit plaintext inline and apply design presets. It is **not** a free-position, arbitrary HTML/CSS Elementor clone, nor does it replace checkout, navigation permissions or brand/product data. Every new block and homepage section still uses the RTEQ schema and reviewed CMS workflow. Responsive breakpoints and accessible product/service workflows remain authored components.

## Release verification

GitHub Actions must pass frontend unit tests/build, backend tests, mobile and desktop POS checks. Staging QA must confirm the section order, display width, bilingual edits, link destinations and typography across public pages. The source merge itself does **not** deploy the staging or public website.
