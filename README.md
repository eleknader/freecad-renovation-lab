# FreeCAD Renovation Lab

Tässä työtilassa tutkitaan, miten FreeCAD BIMillä voi mallintaa remontin, tuottaa vaihekohtaiset piirustukset ja laskea purku- ja täyttömäärät. Lähtötapauksena on ikkuna-aukon leventäminen samassa seinässä.

## Käynnistys macOS:ssa

1. Kehityspohja on varmennettu FreeCAD 26.3.0:lla.
2. Valitse komentopaletista **Tasks: Run Task → FreeCAD: Open renovation lab**. FreeCAD avaa vertailumallin työkopion työtilan omasta `.freecad-dev/gui`-profiilista.
3. Valitse FreeCADissa työtila **Renovation Lab**. Laajenna mallipuusta **1 · Existing** ja **3 · Proposed** ja valitse ensin **Existing wall**, sitten monivalintana **Proposed wall**. Aja **Renovation Lab → Compare wall phases**. Tulos näkyy FreeCADin **Report view** -paneelissa.
4. Avaa **Phase Elevations · TechDraw** nähdäksesi mallin nyky-, purku- ja lopputilakuvat samalla arkilla.

Tehtävä **FreeCAD: Check reference model** ajaa vertailun FreeCADCmd:llä ja muuttaa mallin leveyttä muistissa. Voit ajaa tehtävät myös työtilan päätteessä.

```bash
/bin/bash scripts/freecad-dev.sh gui
/bin/bash scripts/freecad-dev.sh check
```

Käynnistin käyttää oletuksena sovellusta `/Applications/FreeCAD.app`. Muun asennuksen voi valita asettamalla `FREECAD_APP`-ympäristömuuttujan sovelluspaketin poluksi. Lisäosan Python käyttää FreeCADin mukana tulevaa ympäristöä. Työkopio ja FreeCAD-asetukset säilyvät työtilan omassa profiilissa. Käynnistä kehitys-FreeCAD uudelleen Python-muutosten jälkeen.

## Työtilan sisältö

| Kohde | Sisältö |
|---|---|
| [addon/](addon/) | Paikallinen, käynnistyksessä latautuva FreeCAD-lisäosa ja määräkokeen lähdekoodi |
| [scripts/](scripts/) | Eristetty käynnistys ja toistettava BIM-vertailu |
| [Window Opening Renovation – BIM](examples/Window%20Opening%20Renovation%20-%20BIM.FCStd) | Toistettavan kokeen BIM-malli ja TechDraw-vertailu |

Komento vertailee samaa seinää edustavia BIM-seiniä yhteisissä koordinaateissa. Se raportoi geometriset tilavuudet eikä muuta dokumenttia. Ensimmäinen kokeilu kattaa kahden seinävaiheen vertailun. Vaihe-, aukko- ja piirustusautomaatio ovat jatkokehitystä.
