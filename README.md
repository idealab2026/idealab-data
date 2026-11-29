# IDEA LAB · infraestructura de datos

Piloto en preparación en un repositorio institucional público. El productor de cada conjunto conserva su responsabilidad y la fuente canónica; los snapshots de este repositorio son copias verificables, no fuentes autónomas. El único conjunto incorporado en esta etapa es el catálogo público de cobertura de algoritmos de MIDAS: no contiene el ranking operativo ni sirve como base para operaciones o predicciones.

El archivo de origen se contrastó con el blob `6c2b3b15af7edbca152863cc446ab8d4ba90260b` del commit `564ad269a180bef1149786868fe9bccc26ad7d71` de `idealab2026/laboratorio-cuantitativo`. El snapshot conserva sus bytes y SHA-256. La fecha de publicación o disponibilidad del origen no se conoce y figura como `null`.

La licencia de redistribución no se ha identificado y figura explícitamente como `null`; no debe inferirse por el hecho de que el archivo esté disponible en un repositorio público.

## Validación local

```sh
python3 -m unittest -v test_hub test_catalog_sqlite
python3 -c 'import hub; m, d = hub.read_snapshot("output"); print(m["sha256"], len(d["entries"]))'
python3 catalog_sqlite.py output /tmp/idealab-catalog.sqlite
```

Una descarga desde el origen canónico, si hay conexión, puede validarse así:

```sh
python3 hub.py output
```

La descarga identifica primero el commit del productor y recupera su archivo por esa revisión fija. La lectura válida anterior se conserva si falla la descarga o las comprobaciones. Cada snapshot se identifica mediante SHA-256 y el manifiesto cambia mediante reemplazo atómico. La comprobación con la misma versión es idempotente. Los snapshots antiguos se conservan en el directorio; las copias aún no publicadas no constituyen un sistema de backup. Se rechazan cambios de esquema, resultados financieros, identificadores duplicados, JSON ambiguo y ciertos patrones sensibles; estos controles no sustituyen una revisión de privacidad y permisos.

## Estado y límites

- Inventario general de fuentes y permisos: en curso; ningún dataset adicional se incorpora automáticamente.
- Hay workflows preparados para validar, actualizar y publicar mediante GitHub Actions y Pages **solo cuando el repositorio sea público**; no se han ejecutado ni desplegado. Si falla la fuente, el workflow debe fallar antes de publicar y conservar la última versión desplegada. La configuración de Pages y el funcionamiento de los runners siguen pendientes de comprobación.
- El consumo por proyectos aún no está implementado.
- El índice SQLite se reconstruye localmente desde el snapshot: usa tablas relacionales, claves, restricciones e índices. Es un artefacto derivado, no una base central en línea ni un sistema de escritura compartido.
- API REST dinámica, base de datos SQL en línea, controles de acceso de escritura, monitorización y recuperación independiente: pendientes de diseño y verificación.
- Los valores recuperados de un archivo local no reciben una fecha de recuperación inventada. La opción `--source-revision` documenta una revisión facilitada por quien ejecuta el comando; debe respaldarse por una comparación real del blob con esa revisión.
- Se mantendrán el coste cero, las restricciones institucionales y la integridad científica. Ningún proceso altera la fuente original.
