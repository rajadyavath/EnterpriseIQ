# Public portfolio demo

GitHub Pages serves static HTML, CSS, JavaScript and selected synthetic
results. The build regenerates the synthetic dataset from the committed
seed in a temporary directory, runs checked ingestion and executes the real
analytics, hybrid policy ranking and one fixed SQL example. Only aggregates,
public policy excerpts and demo assets are copied to the site. No local
database or model is uploaded, and no free-form prompts are accepted.

To preview: with the locked dependencies installed, create the dist directory
and run **python -m scripts.export_public_demo --output dist/public-preview**
from the repository root. The output directory must not already exist.
Then run **python -m http.server 8080 --bind 127.0.0.1 --directory dist/public-preview**.

The separate local FastAPI and Gemma workflow is fully documented. A live
public model service still needs authentication, abuse controls, operational
monitoring and a verified hosting budget.
