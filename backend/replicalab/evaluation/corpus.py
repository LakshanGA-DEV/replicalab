"""Extraction benchmark: short synthetic papers with known contents.

The documents are written for this benchmark, so the truth is known by construction. They
are NOT real publications and were not annotated by independent reviewers. Results show how
the extractor handles these phrasings and layouts. They do not predict its accuracy on
published papers. The held-out set was written before the rules were frozen, was run only
after that, and must not be used to change the rules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from replicalab.demo.pdf_builder import PaperSpec, TableSpec

# Version 2 names residual networks and momentum, which the extractor could not tell before.
VERSION = "synthetic-corpus-2"
NOTE = "SYNTHETIC BENCHMARK DOCUMENT. Not a real publication."


@dataclass(frozen=True)
class Document:
    key: str
    domain: str
    split: str
    title: str
    abstract: str
    sections: list[tuple[str, list[Any]]]
    truth: dict[str, Any]
    results: dict[str, float]
    conflicts: tuple[str, ...] = ()
    where: dict[str, str] = field(default_factory=dict)

    def spec(self) -> PaperSpec:
        return PaperSpec(
            self.title, ["Corpus Author", "Second Writer"], NOTE, self.abstract, self.sections
        )


T = TableSpec
DEV, HELD = "development", "held-out"

DOCUMENTS: list[Document] = [
    # --- Development set ---
    Document(
        "dev-tabular", "tabular learning", DEV, "Credit Default Prediction with Tree Ensembles",
        "We study credit default prediction on a mid-sized table. Tree ensembles are compared with a linear baseline under one protocol.",
        [("1 Introduction", ["This paper studies default prediction as a binary classification task."]),
         ("2 Data", ["We use the Harbor Credit dataset. The dataset contains 12,480 records with 23 features. Data were obtained from the Harbor open data portal.",
                     "Missing values were replaced with the median. Categorical variables were one-hot encoded and numeric variables were standardized."]),
         ("3 Method", ["The data were split 70/30 into training and test sets, stratified by class. We train a gradient boosting model with n_estimators = 300, "
                       "a maximum depth of 4 and a learning rate of 0.05. The random seed was set to 42."]),
         ("4 Results", [T("Table 1. Test results.", [["Model", "Accuracy", "ROC-AUC"], ["Logistic regression", "0.781", "0.802"], ["Gradient boosting", "0.826", "0.871"]]),
                        "Gradient boosting outperforms the baseline."])],
        {"task": "binary classification", "dataset_name": "Harbor Credit", "sample_count": 12480, "feature_count": 23, "missing_values": "median",
         "encoding": "one-hot", "normalization": "standard", "train_fraction": 0.7, "test_fraction": 0.3, "stratified": True, "model": "gradient_boosting",
         "hp.n_estimators": 300, "hp.max_depth": 4, "learning_rate": 0.05, "seeds": [42]},
        {"accuracy": 0.826, "roc_auc": 0.871}, where={"sample_count": "2 Data", "hp.n_estimators": "3 Method"},
    ),
    Document(
        "dev-deep", "deep learning", DEV, "A Small Network for Vibration Signals",
        "We present a compact neural network for classifying vibration windows. It is trained from scratch on a public benchmark.",
        [("1 Introduction", ["The goal of this work is multi-class classification of bearing faults."]),
         ("2 Experimental Setup", ["We evaluate on the Bearing Faults corpus. The corpus consists of 48,000 samples. We use 80% of the data for training, 10% for validation "
                                   "and 10% for testing.",
                                   "Our model is a multilayer perceptron. We train for 60 epochs with AdamW, a learning rate of 1e-3 and a batch size of 256. "
                                   "Weight decay was set to 0.01 and dropout to 0.2. The loss is cross-entropy. We use cosine annealing and early stopping with patience of 8 epochs. "
                                   "Training ran on a single NVIDIA V100."]),
         ("3 Results", ["Results are averaged over 5 runs.",
                        T("Table 1. Performance on the test set (%).", [["Method", "Accuracy", "Macro F1"], ["MLP (ours)", "96.4 ± 0.3", "95.8 ± 0.4"], ["SVM", "91.0 ± 0.0", "90.2 ± 0.0"]])])],
        {"task": "multiclass classification", "sample_count": 48000, "train_fraction": 0.8, "validation_fraction": 0.1, "test_fraction": 0.1, "model": "mlp",
         "epochs": 60, "optimizer": "AdamW", "learning_rate": 1e-3, "batch_size": 256, "hp.weight_decay": 0.01, "hp.dropout": 0.2, "loss": "cross-entropy",
         "run_count": 5, "dataset_name": "Bearing Faults"},
        {"accuracy": 0.964, "f1_macro": 0.958}, where={"epochs": "2 Experimental Setup"},
    ),
    Document(
        "dev-vision", "computer vision", DEV, "Residual Features for Leaf Disease Images",
        "This work examines convolutional models for leaf images. We report accuracy on a held-out test set.",
        [("1. Data", ["The Leaf Atlas dataset contains 9,200 images. Images were scaled to [0, 1]. We apply data augmentation with random crops."]),
         ("2. Training Details", ["We train a convolutional neural network with stochastic gradient descent for 90 epochs. The batch size was set to 64 and the learning rate was set to 0.1. "
                                  "Seeds were fixed to 0, 1 and 2."]),
         ("3. Results", ["Our model achieves a test accuracy of 93.1% on the test set."])],
        {"sample_count": 9200, "normalization": "minmax", "model": "cnn", "optimizer": "SGD", "epochs": 90, "batch_size": 64, "learning_rate": 0.1,
         "seeds": [0, 1, 2], "run_count": 3, "dataset_name": "Leaf Atlas"},
        {"accuracy": 0.931},
    ),
    Document(
        "dev-text", "natural language processing", DEV, "Lightweight Sentiment Models for Short Reviews",
        "We compare light classifiers for sentiment in short reviews and describe every setting needed to repeat the study.",
        [("1 Task and Data", ["We address binary classification of reviews. We use the Kettle Reviews dataset, which has 25,000 reviews. Texts are represented with TF-IDF."]),
         ("2 Models", ["We use logistic regression with C = 0.5. Performance is estimated with 10-fold cross-validation."]),
         ("3 Results", [T("Table 1. Cross-validated results.", [["Model", "Accuracy (%)", "F1 (macro)"], ["Naive Bayes", "84.2", "0.840"], ["Logistic regression", "88.9", "0.888"]], ruled=True)])],
        {"task": "binary classification", "dataset_name": "Kettle Reviews", "sample_count": 25000, "model": "logistic_regression", "hp.C": 0.5, "cross_validation": 10},
        {"accuracy": 0.889, "f1_macro": 0.888},
    ),
    Document(
        "dev-series", "time-series forecasting", DEV, "Ridge Baselines for Hourly Heat Demand",
        "We revisit linear baselines for heat demand and show that they remain hard to beat.",
        [("1 Problem", ["We consider time-series forecasting of hourly heat demand."]),
         ("2 Data and Methods", ["The North District dataset contains 17,520 observations and 14 predictors. The final 20% of the data for testing were held out. "
                                 "Our model is ridge regression with alpha = 1.0. Rows with missing values were removed."]),
         ("3 Results", [T("Table 1. Test error.", [["Model", "RMSE", "MAE", "R2"], ["Persistence", "4.91", "3.70", "0.62"], ["Ridge regression", "3.18", "2.41", "0.84"]])])],
        {"task": "time-series forecasting", "dataset_name": "North District", "sample_count": 17520, "feature_count": 14, "test_fraction": 0.2, "train_fraction": 0.8,
         "model": "ridge", "hp.alpha": 1.0, "missing_values": "drop"},
        {"rmse": 3.18, "mae": 2.41, "r2": 0.84},
    ),
    Document(
        "dev-conflict", "tabular learning", DEV, "An Inconsistent Report on Nearest Neighbours",
        "This short report describes a nearest neighbour study and, on purpose, contradicts itself.",
        [("1 Methods", ["We use k-nearest neighbors with k = 5. The training set holds 80% of the data for training. Features were normalized with min-max scaling."]),
         ("2 Appendix", ["In all experiments the number of neighbors was 7."]),
         ("3 Results", ["The classifier reached an accuracy of 0.77."])],
        {"model": "knn", "normalization": "minmax", "train_fraction": 0.8, "test_fraction": 0.2}, {"accuracy": 0.77}, conflicts=("hp.n_neighbors",),
    ),
    # --- Held-out set ---
    Document(
        "test-tabular", "tabular learning", HELD, "Which Loans Go Wrong? Forests on Applicant Tables",
        "Loan officers need early warnings. This article evaluates forests on applicant tables and documents the full recipe.",
        [("1 Introduction", ["Our objective is binary classification of loan applications into repaid and defaulted."]),
         ("2 Materials", ["Experiments rely on the Meadow Loans data set. It comprises 30,150 instances described by 18 attributes. Gaps in the table were filled with the column mean.",
                          "Numeric inputs were z-score normalized."]),
         ("3 Experimental Design", ["We hold out 25% of the data for testing and use the remainder for training. The proposed classifier is a random forest with 500 trees and a maximum depth of 12. "
                                    "Each configuration was run with seeds 11, 12 and 13."]),
         ("4 Findings", [T("Table 2. Held-out performance.", [["Classifier", "Acc.", "AUC"], ["Decision tree", "0.713", "0.740"], ["Random forest", "0.802", "0.866"]])])],
        {"task": "binary classification", "dataset_name": "Meadow Loans", "sample_count": 30150, "feature_count": 18, "missing_values": "mean", "normalization": "standard",
         "test_fraction": 0.25, "train_fraction": 0.75, "model": "random_forest", "hp.n_estimators": 500, "hp.max_depth": 12, "seeds": [11, 12, 13], "run_count": 3},
        {"accuracy": 0.802, "roc_auc": 0.866},
    ),
    Document(
        "test-deep", "deep learning", HELD, "Feed-Forward Networks for Gas Sensor Arrays",
        "Sensor arrays drift. We ask how far a plain feed-forward network gets without drift correction.",
        [("1 Methodology", ["We formulate gas identification as multi-class classification. The Airbox collection holds 13,910 measurements with 128 features.",
                            "The network is a feed-forward neural network with two hidden layers of 64 and 32 units. Optimization uses Adam with a learning rate of 5e-4. "
                            "Mini-batches of size 128 were used, and training lasted 40 epochs."]),
         ("2 Evaluation", ["We split the data in a 60/20/20 ratio for training, validation and test.",
                           T("Table 1. Test metrics, mean ± standard deviation over five seeds.",
                             [["Model", "Accuracy (%)", "Weighted F1 (%)"], ["Feed-forward network", "97.2 ± 0.2", "97.1 ± 0.2"], ["k-NN", "92.5 ± 0.0", "92.3 ± 0.0"]])])],
        {"task": "multiclass classification", "sample_count": 13910, "feature_count": 128, "model": "mlp", "hp.hidden_layers": [64, 32], "optimizer": "Adam",
         "learning_rate": 5e-4, "batch_size": 128, "epochs": 40, "train_fraction": 0.6, "validation_fraction": 0.2, "test_fraction": 0.2, "dataset_name": "Airbox",
         "run_count": 5},
        {"accuracy": 0.972, "f1_weighted": 0.971},
    ),
    Document(
        "test-vision", "computer vision", HELD, "Counting Cracks in Concrete from Phone Pictures",
        "Inspection teams take many pictures. We test whether a standard convolutional model finds cracks reliably.",
        [("1 Dataset", ["The Bridge Cracks dataset includes 4,032 images, of which 38% are positive. It can be downloaded from https://data.example.org/cracks."]),
         ("2 Model and Training", ["We fine-tune a ResNet-18 with SGD, momentum 0.9, an initial learning rate of 0.01 and batches of 32 images. Training stops after 30 epochs. "
                                   "Source code is available at https://github.com/example-lab/crack-count."]),
         ("3 Results and Discussion", ["On the test images the model attains an accuracy of 95.6% and an AUC of 0.981."])],
        {"dataset_name": "Bridge Cracks", "sample_count": 4032, "model": "resnet", "optimizer": "SGD", "learning_rate": 0.01, "batch_size": 32, "epochs": 30, "hp.momentum": 0.9,
         "code_url": "https://github.com/example-lab/crack-count"},
        {"accuracy": 0.956, "roc_auc": 0.981},
    ),
    Document(
        "test-text", "natural language processing", HELD, "Support Vector Machines Still Route Tickets Well",
        "Ticket routing is often solved with large models. We report a small support vector machine that is close behind.",
        [("1 Setup", ["The Helpdesk Tickets corpus has 61,204 documents. A linear kernel is used and the regularization parameter C was set to 2. We evaluate a support vector machine with 5-fold "
                      "stratified cross-validation."]),
         ("2 Results", [T("Table 1. Routing quality.", [["System", "Precision (macro)", "Recall (macro)", "F1 (macro)"], ["SVM", "0.871", "0.859", "0.864"], ["Rules", "0.702", "0.655", "0.671"]], ruled=True)])],
        {"dataset_name": "Helpdesk Tickets", "sample_count": 61204, "hp.kernel": "linear", "hp.C": 2.0, "model": "svm", "cross_validation": 5, "stratified": True},
        {"precision_macro": 0.871, "recall_macro": 0.859, "f1_macro": 0.864},
    ),
    Document(
        "test-regression", "tabular regression", HELD, "Boosted Trees for Apartment Rents",
        "We predict monthly rents from listing data and give all settings of the winning model.",
        [("1 Data", ["We work with the City Rents dataset, a table of 8,415 rows and 31 predictors."]),
         ("2 Method", ["Rent is modelled as a regression problem. Our method is gradient boosted trees with 800 boosting rounds, max depth 6 and subsample 0.8. "
                       "An 85/15 split into training and test data was drawn with random seed 2024."]),
         ("3 Results", [T("Table 1. Errors on the test data.", [["Metric", "Linear regression", "Gradient boosting"], ["MAE", "141.0", "98.5"], ["RMSE", "203.7", "152.2"]])])],
        {"dataset_name": "City Rents", "sample_count": 8415, "feature_count": 31, "task": "regression", "model": "gradient_boosting", "hp.n_estimators": 800, "hp.max_depth": 6,
         "hp.subsample": 0.8, "train_fraction": 0.85, "test_fraction": 0.15, "seeds": [2024]},
        {"mae": 98.5, "rmse": 152.2},
    ),
    Document(
        "test-incomplete", "tabular learning", HELD, "A Note with Many Gaps",
        "This note reports a result and leaves out most of what a reader would need to repeat it.",
        [("1 Approach", ["We apply a decision tree classifier to customer data. The learning rate was 0.1 in early trials."]),
         ("2 Later Trials", ["For the final trials the learning rate was 0.3."]),
         ("3 Outcome", ["The model obtained an accuracy of 71%."])],
        {"model": "decision_tree"}, {"accuracy": 0.71}, conflicts=("learning_rate",),
    ),
]  # fmt: skip
