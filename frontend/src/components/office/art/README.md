# The office's art

Everything is drawn in code, one whole pixel at a time, so there are no image files to build. **See every piece in every state at `/office/art`.**

- **One palette:** `palette.ts`, called Cosy. A new colour gets a name there. Only a character's own skin, hair and clothes are in `characters.ts`.
- **One pixel scale:** the whole picture is enlarged by one whole number, so that pixels stay square and sharp. Never draw part of a pixel, or one piece at another scale.
- **Sizes:** a head is 16 by 12 pixels, a body 16 by 7 and a desk 58 by 24. There are no tiles: floorboards are 10 pixels wide and the wall's stripes are 12 apart.
- **Outlines:** one pixel of `ink`, usually with its corners cut off (`block`). The floor, the wall, the rugs and some small details have none.
- **Light:** it comes from above, so a lighter line goes along the top and a darker one below. Mix two colours with `dither`, never with see-through ones.
- **Characters:** each has an outline of their own, so they can be told apart without colour, and a label beside them says who they are. What makes them different is their hair, what they wear and what is on their desk. Never use a stereotype, or a character from somewhere else.
- **Movement:** frame 0 is the still version. A state must also be clear when nothing moves, from its pose and its bubble, and the page says the same in text.
- **Text is not part of the art.** Labels are real text on the page. `PixelText` is only for short titles, and screen readers get the real words.

**Before adding anything,** list it in `CREDITS.json`, with who made it, where it came from and its licence. The tests fail if something is missing. Nothing may come from an existing game. Outside art needs a licence that allows this use.

The art's code must stay under 40 kB (#147), and the tests check that.
