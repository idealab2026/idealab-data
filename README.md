# IDEA LAB · infraestructura de datos

El productor de cada conjunto conserva su fuente canónica y su responsabilidad. Este repositorio mantiene copias trazables y verificables; no altera los datos de origen.

## Conjuntos

- **MIDAS · cobertura de algoritmos:** catálogo público de 64 fichas, sin ranking operativo ni resultados financieros. La aplicación contrasta la copia central con su archivo publicado antes de usarla. El manifiesto y el índice SQLite están en `v1/midas/coverage/` de GitHub Pages.
- **MIDAS · propuestas de investigación:** registro público de dos candidatos, sin señales ni rentabilidades verificadas. La captura vigente se fija por huella y fecha de corte. Cada actualización requiere revisión y conserva la captura anterior. El registro permanece separado de los 64 puestos del catálogo de cobertura.
- **La Telaraña · catálogo de fuentes:** distribuye metadatos ya públicos; no se copian transcripciones ni el registro interno. La Telaraña selecciona el catálogo central al construir la web cuando coincide con su productor; de otro modo conserva el catálogo del proyecto. La ingesta lee un archivo productor independiente de la copia central seleccionada para la web y conserva tanto ese JavaScript como su extracción JSON, cada uno con SHA-256. Se admiten las 100 identidades del productor público hasta F109. Los números F83 a F91 corresponden al catálogo de libros. Los cambios de título, identidad, participantes o enlaces requieren revisión previa. Si la fuente falla, se conserva la última versión válida.

- **Biblioteca de Montecristo · índice de infografías:** 48 referencias a imágenes del libro El conde de Montecristo. El navegador selecciona el índice central si coincide byte a byte con el índice publicado por Biblioteca; si falla, tarda o difiere, usa el del productor. El catálogo de libros, las descripciones y las imágenes no se duplican en este conjunto. La admisión de otros libros requiere revisión.

- **Biblioteca · metadatos de libros y vídeos:** nueve libros y 173 vídeos, con títulos y datos descriptivos básicos; las descripciones extensas, imágenes, enlaces comerciales y datos de canal no se copian. La captura de origen y la proyección están fijadas por huella; cualquier cambio requiere revisión.

- **Línea de la Historia · índice cronológico:** 1.488 identificadores y fechas del archivo principal, sin textos; la aplicación contrasta cada fecha con su origen. La importación no está verificada en general y los cambios históricos requieren revisión.

- **España en Datos · población y crecimiento:** 17 observaciones públicas de la serie de población y el cálculo interanual. El observatorio usa la copia central en la compilación si coincide con su productor y mantiene la alternativa de origen. Las revisiones históricas se ponen en cuarentena; los años nuevos se concilian antes de publicarse. El Drive privado sigue separado.

- **España en Datos · IPC histórico base 2021:** 24 observaciones anuales de 2018–2025 de inflación general, alimentos e índice general, con campos y procedencia conservados desde el observatorio. La tabla del INE es histórica; esta copia no incluye la base posterior y no constituye una verificación independiente de cada cifra. Los cambios necesitan revisión.

- **España en Datos · finanzas públicas 2024:** 99 hechos, siete fuentes y 24 figuras tributarias del productor público. Se conservan los campos, las ediciones estadísticas, el ajuste técnico y la advertencia de que las figuras no son exhaustivas ni sumables. La copia está fijada por huella y requiere revisión ante cualquier cambio. No se ha comprobado independientemente cada cifra y el observatorio todavía no la consume como fuente central.

La licencia de redistribución de los conjuntos no se ha identificado y se registra como `null`; no se deduce de la visibilidad pública. La fecha de disponibilidad original también se deja desconocida cuando no existe evidencia.

El catálogo estructurado `v1/catalog.json` reúne los manifiestos disponibles, recuentos, huellas, estado de la fuente y fechas conocidas; la actualización indica una consulta técnica y no certifica la validez histórica.

- **España en Datos · salarios mensuales EPA, captura de 2024:** 30 observaciones de 2019–2024 de cinco series, contrastadas con la nota del INE publicada el 14/11/2025. El campo original `reference_period` se conserva y no se toma como año observado; la primera disponibilidad histórica de cada valor es desconocida. Los cambios requieren revisión antes de sustituir la captura. Fuente: Instituto Nacional de Estadística, https://www.ine.es/dyngs/Prensa/dsEPA2024.htm; proyección realizada por IDEA LAB. La reutilización de información originada por el INE está sujeta a su [aviso legal](https://www.ine.es/ss/Satellite?L=0&c=Page&cid=1254735849170&p=1254735849170&pagename=Ayuda%2FINELayout), incluida la cita de fuente y la fecha de actualización cuando conste.

- **España en Datos · tasas laborales EPA anuales:** 32 observaciones de actividad, empleo, paro y paro juvenil de 2018–2025. El productor mantiene las filas originales; los valores se contrastaron con las tablas INE 72978, 66031 y 66055 el 1/12/2026. La primera disponibilidad histórica sigue desconocida; cambios requieren revisión. Fuente: Instituto Nacional de Estadística, https://ine.es/jaxiT3/Tabla.htm?t=72978, https://ine.es/jaxiT3/Tabla.htm?t=66031 y https://ine.es/jaxiT3/Tabla.htm?t=66055; proyección realizada por IDEA LAB. La reutilización de datos originales del INE está sujeta a su [aviso legal](https://www.ine.es/ss/Satellite?L=0&c=Page&cid=1254735849170&p=1254735849170&pagename=Ayuda%2FINELayout), incluida la cita de fuente y la fecha de actualización cuando conste.

- **España en Datos · salario mínimo interprofesional:** 18 observaciones de 2018–2026 del productor público, con fechas de publicación y de efecto diferenciadas. En 2021 el salario cambió en septiembre; el importe anualizado a 14 pagas es una referencia, no un ingreso real acreditado. El campo original `reference_period` se conserva literalmente y no representa necesariamente el año observado. La primera disponibilidad histórica es desconocida y la revisión de prórrogas y derogaciones es parcial. Fuente: Ministerio de Trabajo y Economía Social, https://www.mites.gob.es/ y Agencia Estatal Boletín Oficial del Estado, https://www.boe.es/; proyección y adaptación de IDEA LAB sin carácter oficial. Condiciones de uso y atribución: [Ministerio](https://www.mites.gob.es/es/extras/avisolegal.htm) y [BOE](https://www.boe.es/informacion/aviso_legal/). El contexto y las referencias específicas se incluyen en el snapshot.

## Comprobación

```sh
python3 -m unittest -v test_hub test_catalog_sqlite test_telarana_hub test_population_hub test_index_contract test_timeline_hub test_build_catalog
python3 -c 'import hub; m, d = hub.read_snapshot("output"); print(m["sha256"], len(d["entries"]))'
python3 catalog_sqlite.py output /tmp/idealab-catalog.sqlite
python3 check_public.py
```

GitHub Actions valida los contratos y actualiza las instantáneas; GitHub Pages sirve archivos estáticos. La última consulta de origen se refleja en `health.json`, sin inventar la fecha de publicación. Los snapshots anteriores permanecen versionados, pero eso no constituye por sí solo un respaldo independiente.

El índice descargable `v1/catalog.sqlite` reúne los snapshots públicos disponibles en tablas de proyectos, conjuntos y registros; la vista `spain_observations` facilita consultas de población e IPC. Cada conjunto conserva su huella y procedencia. La biblioteca se representa mediante referencias a imágenes, no las imágenes. Los registros se serializan para consulta; los snapshots originales conservan su forma y son la referencia de integridad. Ejemplo: `SELECT year, value, unit FROM spain_observations WHERE indicator_id = 'inflacion_ipc_media_anual' ORDER BY year;`

El mismo índice incorpora `finance_sources`, `finance_facts` y `finance_tax_figures` como tablas derivadas del snapshot de finanzas públicas 2024. Las claves foráneas enlazan cada hecho con su fuente y su categoría superior; los valores conservan el texto original, junto con su edición y estado. Las figuras tributarias llevan restricciones que conservan sus marcas de no exhaustivas y no sumables. Estas tablas son índices reconstruibles, no fuentes independientes ni nuevas cifras. El esquema reconstruido lleva `PRAGMA user_version = 2`; no existe una migración en línea. Por ejemplo: `SELECT f.code, f.value_text, f.unit, f.vintage, s.source_id FROM finance_facts f JOIN finance_sources s USING (dataset_id, source_id) WHERE f.code = 'S13.GASTO';`

La tabla `dataset_context` conserva el contexto de la captura SMI, incluidas sus advertencias y referencias. El índice se reconstruye de forma completa y descargable; no es una migración en línea.

El inventario general, la revisión de derechos, la monitorización y la recuperación independiente siguen abiertos. El índice SQLite es descargable y de lectura local: no es una base de datos central en línea. La API dinámica experimental no está desplegada y los controles de escritura autenticada siguen pendientes. Las copias locales del navegador solo funcionan cuando el propio sitio y su código están disponibles; la navegación completamente offline aún no se ha comprobado.
