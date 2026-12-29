// Kleine Handzeichnungen für leere Ansichten (018, FR-015). Strich wie die Schlaufen der Website, Farben aus den
// Farbschemas (Klassen in app.css). Reiner Schmuck: für Vorlesehilfen unsichtbar, kein Text darin.
const bild = (inhalt) => `<svg class="zeichnung" viewBox="0 0 260 130" aria-hidden="true" focusable="false">${inhalt}</svg>`;

export const ZEICHNUNG = {
  // Ein Heftblatt wird zur Lernseite
  projekte: bild(`
    <path class="m" d="M43 52C54 50 66 50 80 48"/>
    <path d="M14 23C38 18 63 16 88 14C92 46 95 79 97 111C72 116 46 119 23 121C18 88 15 56 14 23Z"/>
    <path class="a duenn" d="M30 21C33 53 36 86 40 118"/>
    <path class="duenn" d="M43 36c3-5 5 4 8-1s5 4 8-1 5 4 8-1 5 3 9-2"/>
    <path class="duenn" d="M44 51c3-5 5 4 8-1s5 4 8-1 5 4 8-1 5 3 11-1"/>
    <path class="duenn" d="M46 66c3-5 5 4 8-1s5 4 8-1 5 2 7 0"/>
    <path d="M52 81C56 111 78 109 84 77"/>
    <path class="a" d="M110 76C118 58 142 50 142 66C142 80 124 78 129 65C134 53 150 60 161 67M151 57C155 60 159 64 162 68C157 69 152 72 148 76"/>
    <path class="m" d="M188 49C200 48 212 48 224 48"/>
    <path d="M177 19C200 16 225 16 246 18C250 49 250 82 247 112C224 115 199 115 176 113C173 82 173 50 177 19Z"/>
    <path class="duenn" d="M176 34C199 32 224 32 247 33M184 26h.1M191 26h.1M198 26h.1M187 49C200 48 213 48 226 47"/>
    <path class="duenn" d="M190 60C190 72 190 84 189 95C205 94 221 94 237 95"/>
    <path class="a" d="M192 92C208 92 222 84 231 61"/>
    <path class="duenn" d="M189 105C204 104 221 104 236 105"/><path class="a punkt" d="M216 104.500h.1"/>`),
};
