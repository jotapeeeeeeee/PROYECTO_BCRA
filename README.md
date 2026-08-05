# 🇦🇷 BCRA Financial Data Pipeline (API + Databricks)

## 📖 Descripción
Pipeline de extracción y transformación de datos económicos de la **API del Banco Central de la República Argentina (BCRA)**. El proyecto obtiene variables financieras clave (como cotización del dólar o inflación), las procesa y las estructura para su análisis temporal.

## 🛠️ Tecnologías utilizadas
- **Databricks** (Notebooks)
- **Python** (Requests, Pandas, PySpark)
- **API REST** (BCRA)
- **Delta Lake**

## 🏗️ Flujo de Procesamiento
1. **Extracción (API)**: Consumo de endpoints del BCRA para obtener datos históricos y actualizados.
2. **Transformación**: Limpieza de datos anidados (JSON), manejo de tipos de fecha y cálculos de variación porcentual.
3. **Carga**: Almacenamiento en tablas Delta para consultas rápidas y visualización.

## 🚀 Instrucciones de Ejecución
1. Clonar el repositorio.
2. Abrir el notebook `.ipynb` en Databricks.
3. Ejecutar las celdas en orden secuencial.
4. *(Opcional)* Configurar variables de entorno para la API Key.

## 📊 Resultados
*(Inserta aquí una captura del gráfico de evolución del dólar o tabla de datos procesados)*

## 🔮 Mejoras futuras
- Orquestar la ejecución diaria con **Azure Data Factory**.
- Crear alertas automáticas cuando la cotización supere ciertos umbrales.
