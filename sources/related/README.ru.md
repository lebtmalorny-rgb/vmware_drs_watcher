# Исследования по размещению ВМ и живой миграции

Для воспроизведения классического Compute DRS отправная точка — две статьи Gulati и патент о стоимости миграции. Ниже — девять дополнительных статей и один доклад. Номера страниц отсчитываются от первой страницы соответствующего PDF. Указания о применении в Watcher — инженерные выводы для проекта. [Gulati, 2011, перевод](../2011-hotcloud-cloud-scale-resource-management.ru.md) · [Gulati, 2012, перевод](../2012-vmware-distributed-resource-management.ru.md) · [US8095929B1, перевод](../US8095929-vmotion-cost-benefit.ru.md)

## Какие работы отвечают на вопросы по Watcher

| Вопрос | Что читать | Что можно проверить на своём стенде |
|---|---|---|
| Сколько CPU и памяти полагается ВМ? | Waldspurger, VMworld 2005, с. 17, 28–29. Waldspurger, OSDI 2002, с. 8–9 | При одинаковом потреблении у двух ВМ могут различаться спрос, вес и фактически полученная доля. Для памяти особенно важна разница между выделенными страницами и рабочим набором. |
| Как обнаружить перегрузку и выбрать ВМ? | Sandpiper, с. 4–7. OpenStack Neat, с. 7–12 | Сопоставить показания хоста и гостя. Повторить решение с недостающими гостевыми метриками и измерить, какие перегрузки оно пропускает. |
| Окупится ли перенос? | Akoush и др., с. 3–8. pMapper, с. 7–13 | Откалибровать прогноз длительности и простоя по фактическим миграциям в своём KVM-кластере. Менять объём памяти, интенсивность записи и доступную полосу независимо. |
| Какие переносы могут идти одновременно? | Entropy, с. 4–6. Kherbache и др., с. 4–8 | Сравнить последовательный и параллельный планы с общим сетевым узким местом. Проверить, что следующий шаг стартует после фактического освобождения нужного ресурса. |
| Как учитывать I/O и длительность эффекта? | Pesto, с. 4–9. Resource Central, с. 8–12 | Для общего хранилища проверить, изменит ли миграция compute-хоста путь I/O. Для предсказания нагрузки измерить ошибку прогноза на отложенных временных интервалах. |

## Первоисточники VMware

1. **Carl Waldspurger. Managing Datacenter Resources Using the VirtualCenter Distributed Resource Scheduler. VMworld, 2005.** На с. 17 разобраны спрос и полагающийся ресурс (entitlement), на с. 27 — допустимость размещения. На с. 29 показана вся цепочка решения: определить entitlement каждой ВМ, сложить по хосту, разделить на его ёмкость, оценить изменение баланса и затраты на перенос. С. 34 показывает расположение DRS и базы данных в VirtualCenter. Это схема раннего Compute DRS. [Слайды автора](https://www.waldspurger.org/carl/papers/drs-vmworld05-slides.pdf#page=29)
2. **Carl Waldspurger. Memory Resource Management in VMware ESX Server. OSDI, 2002.** Описано, как гипервизор оценивает активность памяти статистической выборкой, разделяет память при конкуренции и возвращает её через ballooning. Разбор налога на простаивающую память и выборки на с. 8–9 помогает понять, почему гостевой RSS, выделенная память и рабочий набор дают разные входы для переноса. Перенос метода на KVM потребует проверки доступности и точности измерений на конкретном госте. [PDF автора](https://www.waldspurger.org/carl/papers/esx-mem-osdi02.pdf#page=8)
3. **Ajay Gulati, Ganesha Shanmuganathan, Irfan Ahmad, Carl Waldspurger, Mustafa Uysal. Pesto: Online Storage Performance Management in Virtualized Datacenters. SoCC, 2011.** Третья найденная работа Gulati относится к **Storage DRS**. Авторы связывают задержку, пропускную способность и число незавершённых I/O, строят модель устройства и сравнивают затраты и выгоду переноса виртуального диска. Для compute-стратегии это граница применимости: при переносе ВМ на другой хост перегрузка прежнего общего тома может сохраниться. [PDF соавтора](https://www.waldspurger.org/carl/papers/pesto-socc11.pdf)

## Размещение, консолидация и выбор ВМ

4. **Timothy Wood, Prashant Shenoy, Arun Venkataramani, Mazin Yousif. Black-box and Gray-box Strategies for Virtual Machine Migration. NSDI, 2007.** Sandpiper сопоставляет CPU, память и сеть. На с. 7 относительные загрузки сводятся в показатель объёма нагрузки. Для выбора кандидата вычисляют отношение этого объёма к размеру ВМ в памяти: большой выигрыш при малом объёме копирования повышает приоритет. Авторы различают подход с одними внешними измерениями и подход с гостевой статистикой. Это воспроизводимая альтернативная стратегия для сравнения с DRS. [USENIX, публикация и PDF](https://www.usenix.org/conference/nsdi-07/black-box-and-gray-box-strategies-virtual-machine-migration)
5. **Akshat Verma, Puneet Ahuja, Anindya Neogi. pMapper: Power and Migration Cost Aware Application Placement in Virtualized Systems. Middleware, 2008.** Авторы формулируют размещение на неоднородных серверах как минимизацию потребления при заданной производительности и учитывают цену перехода от текущего размещения к новому. Для Watcher это отдельный эксперимент: сравнивать ожидаемую экономию на одном горизонте с расходами на достижение нового состояния. [PDF IFIP](https://dl.ifip.org/db/conf/middleware/middleware2008/VermaAN08.pdf)
6. **Fabien Hermenier, Xavier Lorca, Jean-Marc Menaud, Gilles Muller, Julia Lawall. Entropy: a Consolidation Manager for Clusters. VEE, 2009.** Ограничения описывают и конечное размещение, и переход из текущего состояния. На с. 4–6 разобраны зависимости, стоимость и длительность действий. Для планировщика Watcher важен случай, когда хост сможет принять ВМ только после завершения другого переноса. Рекомендации могут быть допустимы по отдельности и невыполнимы в произвольном порядке. [PDF автора](https://fhermeni.github.io/pubs/hermenier-vee09.pdf)
7. **Anton Beloglazov, Rajkumar Buyya. OpenStack Neat: a Framework for Dynamic and Energy-Efficient Consolidation of Virtual Machines in OpenStack Clouds. CCPE, онлайн 2014, том 27, 2015, с. 1310–1333.** Ближайший аналог по платформе. Показано разделение мониторинга, локального выявления недогрузки и перегрузки, выбора ВМ и глобального размещения. Авторы описывают стенд из пяти узлов, трассы и методику сравнения. Для Epoxy особенно полезны границы функций и методика нагрузки. Проверка актуальных точек интеграции проведена отдельно в исследовании Watcher. [PDF Университета Мельбурна](https://clouds.cis.unimelb.edu.au/papers/OpenStack-Neat-CCPE.pdf) · [Карточка журнала](https://doi.org/10.1002/cpe.3314)

## Стоимость, планирование миграций и прогноз нагрузки

8. **Sherif Akoush, Ripduman Sohan, Andrew Rice, Andrew W. Moore, Andy Hopper. Predicting the Performance of Virtual Machine Migration. MASCOTS, 2010.** Модели pre-copy сопоставляют доступную полосу и скорость повторного изменения страниц. Общее время переноса и недоступность ВМ рассматриваются отдельно. Эксперименты на Xen показывают, почему две ВМ одинакового размера могут переноситься за разное время. Для KVM нужны измерения конкретного режима миграции. [PDF Кембриджского университета](https://www.cl.cam.ac.uk/~awm22/publication/akoush2010predicting.pdf)
9. **Vincent Kherbache, Éric Madelaine, Fabien Hermenier. Scheduling Live-Migrations for Fast, Adaptable and Energy-Efficient Relocation Operations. UCC, 2015.** Планировщик mVM учитывает профиль записи в память и сетевую топологию при выборе порядка и перекрытия миграций. Авторы сравнивают его с ограничением параллелизма фиксированным числом. Для исполнения в Watcher это обоснование бюджетов общей полосы и теста с конкурирующими путями источник–назначение. [Авторский PDF](https://fhermeni.github.io/pubs/kherbache_ucc15-paper.pdf)
10. **Eli Cortez и др. Resource Central: Understanding and Predicting Workloads for Improved Resource Management in Large Cloud Platforms. SOSP, 2017.** В Azure историю развёртываний используют, в частности, для прогноза времени жизни ВМ и нагрузки CPU. Это источник для отдельного экспериментального прогноза того, сохранится ли ожидаемый эффект размещения. Для воспроизведения классического DRS его модель машинного обучения не требуется. [PDF Microsoft Research](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/10/Resource-Central-SOSP17.pdf)

## Связь с планом 04–06

Работы по планированию миграций помогают определить зависимости и бюджеты хостов и сети в патче 04. Akoush и Kherbache дают величины, которые стоит сопоставлять с наблюдениями выполненных переносов в 05–06. Восстановление после сбоя исполнителя — другая задача: даже точный прогноз длительности не устанавливает, приняла ли Nova конкретный запрос. Для этого проект предусматривает журнал, идентификаторы миграции и сверку состояния. Архитектура OpenStack Neat тоже сама по себе не устанавливает необходимость etcd в Watcher. [План 04–06](../../docs/superpowers/plans/2026-12-08-watcher-drs.ru.md) · [Исследование взаимодействия с Nova](../../OpenStack-DRS-Nova-Placement.ru.md)

Для специфики vSphere 6.x доступны также три отчёта производителя. В руководстве 6.0 описан основной цикл, в отчёте 6.5 на с. 11–13 приведены пороги парного дисбаланса, а материал 6.7 разбирает изменения начального размещения и эвакуации. [vSphere 6.0](https://www.vmware.com/docs/vsphere6-drs-perf) · [vSphere 6.5](https://www.vmware.com/docs/drs-vsphere65-perf) · [vSphere 6.7](https://www.vmware.com/docs/drs-enhancements-vsphere67-perf)

Точные версии десяти дополнительных PDF зафиксированы в [контрольных суммах SHA-256](SHA256SUMS). Имена файлов в этом списке соответствуют локальному каталогу `sources/related`.

## Файлы

| Материал | PDF |
|---|---|
| Waldspurger, память ESX | [PDF](2002-esx-memory.pdf) |
| Waldspurger, Compute DRS | [Слайды](2005-drs-vmworld-slides.pdf) |
| Sandpiper | [PDF](2007-sandpiper.pdf) |
| pMapper | [PDF](2008-pmapper.pdf) |
| Entropy | [PDF у автора](https://fhermeni.github.io/pubs/hermenier-vee09.pdf) |
| Akoush и др. | [PDF](2010-predicting-migration.pdf) |
| Gulati и др., Pesto | [PDF у соавтора](https://www.waldspurger.org/carl/papers/pesto-socc11.pdf) |
| OpenStack Neat | [PDF](openstack-neat.pdf) |
| Kherbache и др. | [Оригинал](2015-scheduling-live-migrations.pdf) · [Русский PDF с рисунками](2015-scheduling-live-migrations.ru.pdf) · [Русский Markdown](2015-scheduling-live-migrations.ru.md) |
| Resource Central | [PDF у Microsoft Research](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/10/Resource-Central-SOSP17.pdf) |

На первой странице Entropy, Pesto и Resource Central указано отдельное условие о разрешении на повторное размещение. В таблице даны прямые ссылки на опубликованные авторами копии. Чтобы собрать все десять файлов в новой копии репозитория и сверить их с исследованными версиями, выполните из корня:

```sh
cd sources/related
curl -fL https://fhermeni.github.io/pubs/hermenier-vee09.pdf -o 2009-entropy.pdf
curl -fL https://www.waldspurger.org/carl/papers/pesto-socc11.pdf -o 2011-gulati-pesto.pdf
curl -fL https://www.microsoft.com/en-us/research/wp-content/uploads/2017/10/Resource-Central-SOSP17.pdf -o 2017-resource-central.pdf
shasum -a 256 -c SHA256SUMS
```
