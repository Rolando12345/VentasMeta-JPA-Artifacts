
# VentasMeta JPA Replication Package

## Overview

This repository provides the experimental datasets, statistical analysis scripts, methodological documentation, and selected supporting evidence associated with the empirical evaluation of JPA query optimization strategies in a multi-tenant SaaS application.

The system under study is VentasMeta, an operational inventory and sales management application implemented using Java, Spring Boot, Spring Data JPA, Hibernate ORM, and MySQL.

The study examines how alternative data access strategies affect response latency, throughput, scalability, CPU utilization, and resident memory consumption under different experimental conditions.

## Experimental Design

The experimental evidence comprises two campaigns.

### Original campaign

- Four treatments: T0, T1, T2, and T3.
- Two business operations: O1 and O2.
- Three dataset scales: S1, S2, and S3.
- Three concurrency levels: 1, 10, and 25 virtual users.
- Ten repetitions per experimental condition.
- 72 experimental conditions.
- 720 experimental runs.
- 1,627,878 measured requests.

### Complementary campaign

- Four treatments: C0, C1, C2, and C3.
- Two business operations: O1 and O2.
- Two dataset scales: S1 and S3.
- Two concurrency levels: 1 and 25 virtual users.
- Five repetitions per experimental condition.
- 32 experimental conditions.
- 160 experimental runs.
- 484,289 measured requests.

The complementary campaign was conducted using harmonized instrumentation settings, independent JVM instances, and randomized execution within experimental blocks.

The original campaign followed a sequential execution protocol and included three execution resumptions. The campaigns are therefore documented and analyzed separately.

### Combined experimental evidence

| Indicator | Value |
|---|---:|
| Experimental campaigns | 2 |
| Experimental conditions | 104 |
| Experimental runs | 880 |
| Measured requests | 2,112,167 |
| Successful requests | 2,112,167 |
| Recorded failed requests | 0 |

The absence of recorded request failures applies to the experimental acceptance criteria and does not establish exhaustive functional correctness.

## Treatments

The original campaign evaluates the following data access strategies:

| Treatment | Strategy |
|---|---|
| T0 | Reference implementation |
| T1 | Pagination-based optimization |
| T2 | DTO-based projection |
| T3 | Optimized data retrieval and association loading |

Treatments C0 through C3 correspond to the respective strategies evaluated under the complementary experimental protocol.

The specific implementation and applicability of each strategy depend on the business operation under evaluation.

## Business Operations

- O1: Inventory listing.
- O2: Initial unfiltered sales listing.

The workload uses experimental identities associated with a single company. Although the application supports multiple tenants, the workload does not represent simultaneous requests from multiple independent tenants.

## Measurement Protocol

The original experimental protocol comprises:

| Phase | Duration |
|---|---:|
| Warm-up | 60 seconds |
| Measurement | 60 seconds |
| Cooldown | 60 seconds |
| Inter-run pause | 30 seconds |

The experimental workload was generated using Grafana k6. Process-level resource measurements were collected using Python and psutil.

The experimental run constitutes the statistical unit of analysis. Individual HTTP requests are not treated as independent experimental replicates.

## Performance Metrics

The repository includes measurements and analyses associated with:

- Mean response latency.
- Median response latency.
- P90, P95, and P99 response latency.
- Throughput in requests per second.
- Mean and maximum process CPU utilization.
- Mean and maximum resident set size (RSS).
- Request counts and error rates.
- CPU efficiency indicators.
- Scalability ratios.
- Statistical effect sizes and confidence intervals.

Process CPU utilization may exceed 100% when multiple processor cores are used. RSS represents process resident memory rather than JVM heap occupancy.

Condition-level latency percentiles summarize run-level percentiles and should not be interpreted as percentiles calculated from pooled HTTP requests.

## Repository Structure

```text
VentasMeta-JPA-Replication-Package/
|-- analysis/
|   |-- descriptive/
|   |-- inferential/
|   |-- sensitivity/
|   |-- pareto/
|   |-- sql-diagnostics/
|   |-- decision-framework/
|-- configuration/
|   |-- original/
|   |-- complementary/
|-- data/
|   |-- original/
|   |-- complementary/
|-- documentation/
|-- evidence/
|-- figures/
|   |-- final/
|   |-- vector/
|   |-- tiff/
|   |-- scripts/
|   |-- data/
|-- results/
|-- scripts/
|   |-- original/
|   |-- complementary/
|   |-- shared/
|-- checksums/
|-- README.md
```

## Experimental Datasets

The primary run-level datasets are located at:

```text
data/original/dataset_maestro.csv
data/complementary/dataset_complementario.csv
```

These datasets contain the experimental factors, execution identifiers, performance measurements, resource measurements, and execution status information.

Personal filesystem paths have been sanitized for public distribution. External evidence references do not necessarily correspond to files included in this repository.

## Consolidated Experimental Results

The following workbook provides a consolidated representation of the experimental datasets and statistical results:

```text
results/VentasMeta_JPA_Experimental_Results.xlsx
```

The workbook contains 20 worksheets, including the original and complementary datasets, descriptive statistics, inferential comparisons, CPU efficiency analyses, scalability results, temporal analyses, Pareto analyses, and the decision framework.

The CSV datasets constitute the primary machine-readable sources for computational reproduction.

## Computational Environment

The computational reproduction scripts were verified using:

| Component | Version |
|---|---|
| Python | 3.14.6 |
| NumPy | 2.5.1 |
| pandas | 3.0.5 |
| SciPy | 1.18.1 |
| Matplotlib | 3.11.1 |
| openpyxl | 3.1.5 |
| psutil | 7.2.2 |

These versions describe the environment used for repository-level computational verification. They do not necessarily represent the historical environment of every experimental execution.

Historical dependency information is retained separately under the configuration directory.

## Computational Reproduction

Clone the repository and open a terminal in its root directory.

Install the required Python dependencies:

```bash
python -m pip install -r requirements.txt
```

### Descriptive analysis

Recalculate the selected descriptive statistics:

```bash
python analysis/reproduce_descriptive.py
```

Verify the recalculated statistics against the reference results:

```bash
python analysis/verify_descriptive.py
```

### Inferential analysis

Recalculate the original and complementary statistical analyses:

```bash
python analysis/reproduce_inferential.py
```

Recalculate the complementary scalability results:

```bash
python analysis/reproduce_scalability.py
```

Verify the reproduced statistical outputs:

```bash
python analysis/verify_inferential.py
```

These procedures operate on the distributed experimental datasets and do not require execution of the VentasMeta application, MySQL, or k6.

The reproduction wrappers adapt input and output locations while preserving the statistical procedures and random seeds of the corresponding analysis scripts.

## Statistical Methodology

The statistical analyses include:

- Run-level descriptive statistics.
- Bootstrap confidence intervals.
- Mann-Whitney U comparisons for the original campaign.
- Cliff's delta effect sizes.
- Paired bootstrap comparisons for the complementary campaign.
- Exact sign-flip tests.
- Rank-biserial effect sizes.
- Holm multiple-comparison corrections.
- Scalability and temporal sensitivity analyses.

The original and complementary campaigns use different experimental protocols and statistical comparison procedures.

Statistical inference must be interpreted in accordance with the experimental design, sample sizes, potential temporal dependence, and methodological limitations.

## Computational Verification Results

Repository-level computational verification produced the following results:

| Verification | Result |
|---|---:|
| Experimental runs processed | 880 |
| Experimental conditions processed | 104 |
| Selected descriptive values verified | 2,440 |
| Statistical CSV files compared | 16 |
| Statistical CSV files verified | 16 |
| Numeric values checked in CSV verification | 46,083 |
| Discrepancies detected | 0 |
| Unreproduced files in the selected comparison set | 0 |

The numerical comparison used the following tolerances:

- Relative tolerance: 1e-8.
- Absolute tolerance: 1e-6.

Verification reports are available at:

```text
checksums/descriptive_reproduction_verification.json
checksums/inferential_reproduction_verification.json
```

The descriptive and CSV verification counts may overlap and should not be interpreted as independent sets of statistical observations.

These results establish computational equivalence for the verified outputs within the specified numerical tolerances. They do not establish independent experimental replication.

## Figures

The repository contains the 16 figures associated with the manuscript, distributed in five formats:

- PNG: figures/final/ (800 DPI).
- SVG, PDF, and EPS: figures/vector/.
- TIFF: figures/tiff/ (800 DPI).

To regenerate all figures from the repository root, run:

```bash
python figures/scripts/build_v35.py
```

The figure-generation script uses repository-relative paths and does not require the VentasMeta application or the manuscript document.

Successful regeneration of all 16 figures was verified on Windows. All 16 SVG files were checked for embedded raster images, with none detected.

Graphical regeneration does not establish independent experimental replication or pixel-identical rendering across platforms.

Additional instructions are available in figures/REGENERATION.md.

## SQL Diagnostics

The SQL diagnostic evidence includes selected query execution measurements, index information, execution-plan results, and supporting diagnostic summaries.

These diagnostic experiments are distinct from the main workload campaigns and should be interpreted separately.

## Data Integrity

The checksums directory contains integrity records, source provenance information, and computational verification reports.

Historical source hashes document the original evidence. Sanitized public artifacts may have different hashes because of filesystem path removal and portability adaptations.

## Scope and Limitations

This repository supports computational reproduction of the verified statistical analyses using the distributed experimental datasets.

The following materials are not included in the public distribution:

- Proprietary VentasMeta Java application source code.
- Commercial authentication and authorization implementations.
- Production credentials.
- Commercial database contents.
- Complete raw execution logs and event traces.

Consequently, full independent execution of the original application-level experiments is outside the scope of this public package.

The experimental scripts and methodological documentation are provided to support transparency and understanding of the experimental procedures.

Some historical scripts require external evidence, application artifacts, or environment-specific configuration.

## Citation

Citation metadata is provided in the CITATION.cff file.

## Research Context

This repository accompanies a scientific manuscript on the empirical evaluation of JPA query optimization strategies in multi-tenant SaaS applications.

Publication metadata and persistent identifiers will be updated when available.
