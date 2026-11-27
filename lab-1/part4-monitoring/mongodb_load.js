
const collection = db.getCollection("monitoring_load_lab");

// Удаляем результаты предыдущего теста, если они есть.
collection.drop();

print("Начинаем генерацию тестовых данных...");

// Создаём 10 000 документов пакетами по 500.
const batchSize = 500;
const totalDocuments = 10000;

for (let i = 0; i < totalDocuments; i += batchSize) {
    const documents = [];

    for (let j = i; j < i + batchSize; j++) {
        documents.push({
            test_id: j,
            category: "category_" + (j % 20),
            score: Math.floor(Math.random() * 1000),
            value: Math.random() * 10000,
            description: "Monitoring test document " + j,
            createdAt: new Date()
        });
    }

    collection.insertMany(documents);
}

print("Добавлено документов: " + collection.countDocuments());

// Выполняем нагрузочные операции в течение 120 секунд.
print("Начинаем нагрузочный тест на 120 секунд...");

const endTime = Date.now() + 120000;
let iteration = 0;

while (Date.now() < endTime) {

    // 1. Поиск документов без индекса по score.
    collection.find({
        score: { $gte: 500 }
    }).sort({
        createdAt: -1
    }).limit(100).toArray();

    // 2. Агрегация и группировка.
    collection.aggregate([
        {
            $match: {
                score: { $gte: 300 }
            }
        },
        {
            $group: {
                _id: "$category",
                averageScore: { $avg: "$score" },
                total: { $sum: 1 }
            }
        },
        {
            $sort: {
                averageScore: -1
            }
        }
    ]).toArray();

    // 3. Обновление документов.
    collection.updateMany(
        {
            score: { $lt: 300 }
        },
        {
            $inc: {
                value: 1
            }
        }
    );

    // 4. Подсчёт документов.
    collection.countDocuments({
        score: { $gte: 700 }
    });

    iteration++;

    if (iteration % 10 === 0) {
        print("Выполнено циклов: " + iteration);
    }
}

print("Нагрузочный тест завершён.");
print("Всего циклов: " + iteration);
print("Количество документов: " + collection.countDocuments());
