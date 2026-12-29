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
  // Das Handy fotografiert ein Heftblatt
  fotos: bild(`
    <path class="m" d="M47 58C59 56 72 55 86 54"/>
    <path d="M18 29C43 24 69 21 95 19C99 50 102 82 104 112C78 116 52 120 28 122C23 91 20 60 18 29Z"/>
    <path class="a duenn" d="M34 26C37 57 40 89 44 120"/>
    <path class="duenn" d="M47 42c3-5 5 4 8-1s5 4 8-1 5 4 8-1 5 3 11-2"/>
    <path class="duenn" d="M48 57c3-5 5 4 8-1s5 4 8-1 5 4 8-1 5 3 11-1"/>
    <path class="duenn" d="M50 73c3-5 5 4 8-1s5 4 8-1 5 2 7 0"/>
    <path class="duenn" d="M54 105C61 82 70 80 75 92C79 101 86 98 91 84"/>
    <path class="a duenn" d="M112 27C126 30 140 34 154 39M116 105C129 102 143 98 156 92"/>
    <path d="M174 13C190 11 207 11 223 13C229 14 231 17 231 23C233 52 233 81 231 109C231 115 228 118 222 118C206 120 190 120 175 118C169 118 167 115 166 109C164 81 164 52 166 23C166 17 168 14 174 13Z"/>
    <path class="duenn" d="M192 20C196 19 201 19 205 20M173 28C190 27 207 27 224 28C225 50 225 73 224 95C207 96 190 96 173 95C172 73 172 50 173 28Z"/>
    <path class="duenn" d="M185 41C194 39 203 38 212 37C214 53 215 69 216 84C207 86 198 87 189 88C187 72 186 57 185 41Z"/>
    <path class="duenn" d="M193 52c2-3 4 3 6 0s4 2 7-1M194 63c2-3 4 3 6 0s4 2 7-1M195 74c2-3 4 3 6 0"/>
    <path class="a punkt" d="M198.500 106.500h.1"/>`),
  // Die Lupe liest die Handschrift
  transkripte: bild(`
    <path class="m" d="M80 57C90 56 100 55 110 55"/>
    <path d="M57 17C95 13 134 11 172 11C176 45 178 80 179 114C141 118 102 121 64 121C60 87 58 52 57 17Z"/>
    <path class="duenn" d="M78 36c4-6 6 5 10-1s6 5 10-1 6 5 10-1 6 5 10-1 6 4 13-2"/>
    <path class="duenn" d="M80 57c4-6 6 5 10-1s6 5 10-1 6 4 11-1"/>
    <path class="duenn" d="M81 79c4-6 6 5 10-1s6 5 10-1 6 3 9-1"/>
    <path class="duenn" d="M82 100c4-6 6 5 10-1s6 5 10-1 6 4 11-1"/>
    <path class="a" d="M144 47C160 45 171 57 171 72C171 88 160 98 145 98C130 98 119 87 119 72C120 58 130 48 146 47"/>
    <path class="a" d="M162 91C175 101 188 110 200 120M166 87C179 97 192 107 204 116C206 119 203 122 200 120"/>
    <path class="duenn" d="M131 66C141 65 151 65 160 66M132 79C139 78 146 78 153 79"/>`),
  // Abhaken, was kontrolliert ist
  generieren: bild(`
    <path class="m" d="M91 38C106 37 121 36 137 36"/>
    <path d="M44 15C82 11 120 10 158 11C161 45 162 79 161 113C124 117 87 119 50 118C46 84 44 49 44 15Z"/>
    <path class="duenn" d="M62 30C67 29 72 29 77 29C78 34 78 39 77 44C72 45 67 45 63 45C62 40 62 35 62 30Z"/>
    <path class="a" d="M64 35C67 38 69 41 71 43C75 34 80 27 87 21"/>
    <path class="duenn" d="M91 38C106 37 122 36 138 37"/>
    <path class="duenn" d="M63 59C68 58 73 58 78 58C79 63 79 68 78 73C73 74 68 74 64 74C63 69 63 64 63 59ZM92 67C105 66 118 65 131 66"/>
    <path class="duenn" d="M64 88C69 87 74 87 79 87C80 92 80 97 79 102C74 103 69 103 65 103C64 98 64 93 64 88ZM93 96C103 95 113 95 123 95"/>
    <path d="M205 31C209 28 219 34 218 39C206 60 194 80 182 100C178 103 174 105 170 108C170 103 170 98 171 93C182 72 193 52 205 31Z"/>
    <path class="duenn" d="M171 93C175 94 180 97 182 100M199 42C204 43 209 46 212 50"/>
    <path class="a duenn" d="M170 108C171 106 171 105 171 103"/>`),
  // Die fertige Lernseite im Browser
  vorschau: bild(`
    <path class="m" d="M65 46C82 45 99 45 117 45"/>
    <path d="M45 13C101 10 158 10 215 13C218 46 218 80 215 114C158 117 102 117 46 114C43 80 43 46 45 13Z"/>
    <path class="duenn" d="M44 29C101 27 159 27 216 29M53 21h.1M60 21h.1M67 21h.1M64 46C82 45 100 44 118 45"/>
    <path class="duenn" d="M64 59C80 58 96 58 111 59M64 69C77 68 91 68 104 69"/>
    <path class="duenn" d="M65 84C75 83 86 83 96 84C98 88 98 95 96 99C86 100 75 100 65 99C63 95 63 88 65 84Z"/>
    <path class="duenn" d="M137 42C136 62 136 82 137 101C157 100 178 100 199 101"/>
    <path class="a" d="M141 95C152 95 156 53 168 53C179 53 180 80 195 47"/>
    <path class="a punkt" d="M168 53h.1"/>
    <path class="duenn" d="M100 88C103 95 106 102 109 109C111 106 112 104 113 102C116 101 119 100 122 99C115 95 107 91 100 88Z"/>`),
  // Aufgeschlagenes Heft mit Dreieck, Integral und Wurzel
  formelsammlung: bild(`
    <path class="m" d="M160 88C174 87 188 87 203 88"/>
    <path d="M130 27C108 14 77 12 45 18C42 47 42 77 45 106C77 100 108 102 130 115C152 102 183 100 215 106C218 77 218 47 215 18C183 12 152 14 130 27Z"/>
    <path d="M130 27C131 56 131 86 130 115"/>
    <path class="duenn" d="M62 75C78 73 94 73 111 76C110 61 110 47 109 33C94 47 78 61 62 75ZM102 75C102 72 102 70 102 67C105 67 107 67 110 68"/>
    <path class="duenn" d="M62 91C74 89 86 89 98 92"/>
    <path class="a" d="M165 32C163 26 157 28 156 35C154 46 155 56 153 66C152 73 146 74 145 68"/>
    <path class="duenn" d="M169 52C171 50 173 51 174 53C176 58 178 63 183 70C187 58 190 46 193 34C198 33 202 33 206 34M195 47C198 52 201 57 205 62M205 46C201 52 198 57 194 63"/>
    <path class="duenn" d="M160 88C174 87 188 87 203 88"/>`),
  // Die Lernseite fliegt als Papierflieger hinaus
  export: bild(`
    <path class="m" d="M34 50C46 49 58 49 70 49"/>
    <path d="M23 20C46 17 69 17 92 19C95 50 95 82 92 112C69 115 46 115 22 113C19 82 19 51 23 20Z"/>
    <path class="duenn" d="M22 35C45 33 69 33 93 34M30 27h.1M37 27h.1M44 27h.1M33 50C46 49 59 48 72 49"/>
    <path class="duenn" d="M36 62C36 74 36 85 35 96C50 95 66 95 82 96"/>
    <path class="a" d="M39 93C54 93 68 85 76 63"/>
    <path class="a duenn" d="M104 91C123 104 145 98 149 82C152 68 133 65 133 79C133 94 157 91 172 75"/>
    <path d="M236 19C213 29 190 39 168 50C175 54 182 58 189 62C205 48 220 34 236 19C228 41 220 62 211 84C205 78 199 73 194 68"/>
    <path d="M189 62C190 70 191 78 192 87C196 82 200 78 203 76"/>`),
};
