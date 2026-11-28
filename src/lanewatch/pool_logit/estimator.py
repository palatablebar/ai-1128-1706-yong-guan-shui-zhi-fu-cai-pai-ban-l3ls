from sklearn.linear_model import LogisticRegression


def fit_pool_deviation_estimator(features, lab_result_outcomes):
    if features.ndim != 2 or len(features) != len(lab_result_outcomes):
        raise ValueError('misaligned_training_rows')
    pool_deviation_estimator = LogisticRegression(C=1.15, max_iter=300, solver="lbfgs")
    pool_deviation_estimator.fit(features, lab_result_outcomes)
    return pool_deviation_estimator
