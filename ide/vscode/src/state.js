const analysisCache = new Map();

let globalStoragePath = null;

function getGlobalStoragePath() {
    return globalStoragePath;
}

function setGlobalStoragePath(storagePath) {
    globalStoragePath = storagePath;
}

module.exports = {
    analysisCache,
    getGlobalStoragePath,
    setGlobalStoragePath
};
