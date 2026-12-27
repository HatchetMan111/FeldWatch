export default function Method() {
  return (
    <details className="card method">
      <summary>Methode &amp; Grenzen</summary>
      <p className="muted">
        NDVI aus Sentinel-2 L2A (B04/B08, 10 m), Wolkenmaske über das SCL-Band.
        Frames zwischen Überflügen linear interpoliert. Auffälligkeiten werden gegen den
        gleichen Zeitraum früherer Jahre und die vorherige Aufnahme geprüft.
      </p>
      <pre>
        {`CC   = clip(1.22 · NDVI − 0.21, 0, 0.8)
Kcb  = 1.13 · CC + 0.14
ETc  = Kcb · ETo
m³   = mm · Fläche / 1000`}
      </pre>
      <p className="muted">
        Kalibriert für grüne Blätter und CC ≤ 0,8 (Trout &amp; Johnson 2007).
        Unbewachsener Boden, Netze und Beschattung unterschätzen den Bedarf.
        Das Ergebnis ist eine Orientierung, keine Bewässerungsanweisung.
      </p>
      <p className="muted">
        Wetter &amp; Feldarbeit: tägliche Tmin/Tmax, Wind, Regenrisiko und Bodentemperatur
        (0–7 cm) aus demselben Open-Meteo-Modell wie ETo. Spritzfenster (Wind &lt; 20 km/h,
        Regenrisiko ≤ 30 %) und Frosthinweis (Tmin ≤ 0 °C) sind grobe Faustregeln —
        keine Fachberatung; Grenzwerte je Kultur, Mittel und Witterung anders.
        Bodentemperatur ist modellderiviert und ersetzt keine Messung im Feld.
      </p>
      <p className="muted">
        Grünland-Monitoring (Aufwuchs, Schnitte, Erntetagebuch): Trockenmasse aus NDVI,
        Rohprotein aus der Wärmesumme seit dem letzten Schnitt (Gradtage Basis 5 °C,
        Open-Meteo-Historie + Prognose). Schnitte werden aus einem deutlichen NDVI-Abfall
        zwischen zwei Aufnahmen geschätzt und lassen sich im Erntetagebuch bestätigen,
        korrigieren oder ergänzen. Das Schnittfenster (16–20 % Rohprotein) ist wie bei
        SatGrass ein Indikator aus Ertrag und Qualität, keine Handlungsanweisung.
      </p>
      <pre>
        {`TM  = 6,5 · clip((NDVI − 0,15) / 0,65, 0, 1,25)^1,15   [t/ha]
GDD = Σ max(0, T_mittel − 5 °C) seit Schnitt/Saisonbeginn
RP  = clip(26 − 0,015 · GDD, 10, 24)                     [%]
Schnitt = NDVI-Abfall ≥ 0,12 (≤ 14 Tage) bzw. 0,16 (≤ 21 Tage)`}
      </pre>
      <p className="muted">
        Die Grünland-Werte sind eine transparente Heuristik, kein trainiertes Ertragsmodell
        (SatGrass nutzt ein Neuronales Netz mit Felddaten). Düngung, Bestandszusammensetzung,
        Weide und Teilflächen-Mahd verschieben die Schätzungen. Feldgrenzen aus InVeKoS oder
        eigener Zeichnung, keine amtliche Ertragsfeststellung.
      </p>
      <p className="muted">
        Quellen: Copernicus Sentinel-2, Open-Meteo (CC BY 4.0), Luftbilder von Esri.
        Grünland-Idee und Kennzahlen orientieren sich an SatGrass (satgrass.at), ohne Code
        oder Daten zu übernehmen.
      </p>
    </details>
  );
}
